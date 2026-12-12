"""Zolvane performance benchmark (Phase 6) — measured, not estimated.

Runs a real ``zolvane run`` subprocess on the gallery example and
measures, over real HTTP/WebSocket traffic:

1. **Session creation latency** — sequential ``POST /api/sessions``.
2. **WebSocket event round-trip** on the gallery page, for protocol 1
   (full-tree replies) and protocol 2 (patch replies).
3. **Concurrent sessions** — N sessions in parallel threads, each
   doing K clicks; per-click latency and aggregate throughput.
4. **Memory per session** — measured in-process with ``tracemalloc``:
   the traced Python allocations attributable to one session's
   server-side state (state dict, tree, handler/input registries)
   after rendering the gallery page. This excludes interpreter
   baseline, the ASGI stack's per-connection buffers and all
   browser-side memory — it is a per-session *state* cost, labelled
   as such wherever the number is quoted.

Usage (from the repository root, with the dev environment installed)::

    python benchmarks/benchmark.py [--sessions 20] [--clicks 20]
        [--concurrent-sessions 50] [--concurrent-clicks 5]
        [--memory-sessions 100]

Every number this script prints comes from the run that printed it.
Timings depend heavily on the machine; docs/PERFORMANCE.md records
the environment alongside the figures. CI runs this script only as a
smoke test with tiny parameters and asserts nothing about timings
(shared CI runners make timing assertions flaky and meaningless).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import socket
import statistics
import subprocess
import sys
import threading
import time
import tracemalloc
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
GALLERY = REPO_ROOT / "examples" / "gallery.py"


def _ensure_importable() -> None:
    """Allow running from a bare checkout (src layout) as well as from
    an installed environment."""
    try:
        import zolvane  # noqa: F401
    except ImportError:
        sys.path.insert(0, str(REPO_ROOT / "src"))


def stats(values: list[float]) -> str:
    ordered = sorted(values)
    p95 = ordered[min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))]
    return (
        f"mean {statistics.fmean(values) * 1000:8.2f} ms | "
        f"median {statistics.median(values) * 1000:8.2f} ms | "
        f"p95 {p95 * 1000:8.2f} ms | "
        f"min {ordered[0] * 1000:8.2f} ms | max {ordered[-1] * 1000:8.2f} ms"
    )


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def find_button_id(tree: dict[str, Any]) -> str:
    stack = list(tree["children"])
    while stack:
        node = stack.pop()
        if node["type"] == "button" and not node["props"].get("disabled"):
            return str(node["id"])
        stack.extend(node.get("children", []))
    raise AssertionError("no clickable button in the gallery tree")


class Server:
    def __init__(self) -> None:
        import httpx2 as httpx

        self.port = free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "zolvane.cli",
                "run",
                str(GALLERY),
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self.http = httpx.Client(trust_env=False, timeout=30.0)
        deadline = time.monotonic() + 60.0
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                output = self.proc.stdout.read() if self.proc.stdout else ""
                raise RuntimeError(f"benchmark server exited early:\n{output}")
            try:
                if self.http.get(self.base_url + "/health").status_code == 200:
                    return
            except Exception:
                pass
            time.sleep(0.2)
        raise RuntimeError("benchmark server did not come up in time")

    def stop(self) -> None:
        self.http.close()
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=10)

    def create_session(self, protocol: int = 1) -> dict[str, Any]:
        response = self.http.post(
            self.base_url + "/api/sessions", json={"path": "/", "protocol": protocol}
        )
        response.raise_for_status()
        payload: dict[str, Any] = response.json()
        return payload


def measure_creation(server: Server, count: int) -> list[float]:
    latencies = []
    for _ in range(count):
        start = time.perf_counter()
        server.create_session()
        latencies.append(time.perf_counter() - start)
    return latencies


def measure_round_trip(server: Server, protocol: int, clicks: int) -> list[float]:
    from websockets.sync.client import connect

    payload = server.create_session(protocol=protocol)
    session_id = payload["session_id"]
    button_id = find_button_id(payload["tree"])
    latencies = []
    with connect(f"ws://127.0.0.1:{server.port}/ws/{session_id}", proxy=None) as ws:
        for _ in range(clicks):
            start = time.perf_counter()
            ws.send(json.dumps({"type": "event", "element_id": button_id, "event": "click"}))
            reply = json.loads(ws.recv())
            latencies.append(time.perf_counter() - start)
            assert reply["type"] in ("tree", "patch"), reply
    return latencies


def measure_concurrency(server: Server, sessions: int, clicks: int) -> tuple[list[float], float]:
    from websockets.sync.client import connect

    payloads = [server.create_session() for _ in range(sessions)]
    latencies: list[float] = []
    lock = threading.Lock()
    errors: list[BaseException] = []

    def worker(payload: dict[str, Any]) -> None:
        try:
            button_id = find_button_id(payload["tree"])
            url = f"ws://127.0.0.1:{server.port}/ws/{payload['session_id']}"
            with connect(url, proxy=None) as ws:
                for _ in range(clicks):
                    start = time.perf_counter()
                    ws.send(
                        json.dumps({"type": "event", "element_id": button_id, "event": "click"})
                    )
                    reply = json.loads(ws.recv())
                    elapsed = time.perf_counter() - start
                    assert reply["type"] in ("tree", "patch"), reply
                    with lock:
                        latencies.append(elapsed)
        except BaseException as exc:  # surfaced after join
            with lock:
                errors.append(exc)

    threads = [threading.Thread(target=worker, args=(payload,)) for payload in payloads]
    start_all = time.perf_counter()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    wall = time.perf_counter() - start_all
    if errors:
        raise RuntimeError(f"concurrency workers failed: {errors!r}")
    return latencies, wall


def measure_memory_per_session(count: int) -> float:
    """Traced bytes per session (gallery page), warmup excluded."""
    _ensure_importable()
    from zolvane.cli import load_app
    from zolvane.session import SessionStore

    app = load_app(GALLERY)
    store = SessionStore()
    tracemalloc.start()
    try:
        warmup = store.create("/")
        app.render(warmup)
        baseline, _ = tracemalloc.get_traced_memory()
        for _ in range(count):
            session = store.create("/")
            app.render(session)
        current, _ = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return (current - baseline) / count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sessions", type=int, default=20, help="session creations to time")
    parser.add_argument("--clicks", type=int, default=20, help="WS round-trips per protocol")
    parser.add_argument(
        "--concurrent-sessions", type=int, default=50, help="parallel sessions in the load phase"
    )
    parser.add_argument(
        "--concurrent-clicks", type=int, default=5, help="clicks per concurrent session"
    )
    parser.add_argument(
        "--memory-sessions", type=int, default=100, help="sessions in the memory measurement"
    )
    args = parser.parse_args(argv)

    _ensure_importable()
    print("Zolvane benchmark — gallery example, real server subprocess")
    print(
        f"environment: Python {platform.python_version()} on {platform.platform()}, "
        f"{os.cpu_count()} CPUs visible"
    )
    print("(timings are from THIS run on THIS machine — see docs/PERFORMANCE.md)\n")

    server = Server()
    try:
        creation = measure_creation(server, args.sessions)
        print(f"session creation (n={args.sessions}):        {stats(creation)}")

        for protocol in (1, 2):
            latencies = measure_round_trip(server, protocol, args.clicks)
            print(f"WS round-trip protocol {protocol} (n={args.clicks}):   {stats(latencies)}")

        latencies, wall = measure_concurrency(
            server, args.concurrent_sessions, args.concurrent_clicks
        )
        total_clicks = args.concurrent_sessions * args.concurrent_clicks
        print(
            f"concurrent: {args.concurrent_sessions} sessions x "
            f"{args.concurrent_clicks} clicks = {total_clicks} clicks in "
            f"{wall:.2f} s ({total_clicks / wall:.1f} clicks/s)"
        )
        print(f"concurrent click latency (n={len(latencies)}):  {stats(latencies)}")
    finally:
        server.stop()

    per_session = measure_memory_per_session(args.memory_sessions)
    print(
        f"\nmemory per session (tracemalloc, gallery page, "
        f"n={args.memory_sessions}): {per_session:,.0f} bytes "
        f"({per_session / 1024:.1f} KiB) of traced Python allocations"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
