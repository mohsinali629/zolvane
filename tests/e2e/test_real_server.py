"""Real-server test: boot the actual CLI + uvicorn in a subprocess and
drive examples/counter.py over real HTTP and WebSocket connections.

This is not a browser test — no browser/Playwright is available in the
development environment (see PROJECT_STATUS.md). It exercises the same
HTTP/WebSocket protocol the browser frontend uses, against a real socket.
"""

import json
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

httpx = pytest.importorskip("httpx2")
websockets_sync = pytest.importorskip("websockets.sync.client")

REPO_ROOT = Path(__file__).resolve().parents[2]
COUNTER_EXAMPLE = REPO_ROOT / "examples" / "counter.py"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def http_client() -> Any:
    # trust_env=False: CI/dev sandboxes may export *_proxy variables that
    # must not intercept loopback traffic to the test server.
    return httpx.Client(trust_env=False, timeout=5.0)


def wait_for_server(base_url: str, proc: subprocess.Popen[str], timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            output = proc.stdout.read() if proc.stdout else ""
            raise AssertionError(f"server exited early with code {proc.returncode}:\n{output}")
        try:
            with http_client() as http:
                response = http.get(base_url + "/")
            if response.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.2)
    raise AssertionError("server did not come up in time")


def texts(tree: dict[str, Any]) -> list[str]:
    return [
        str(node["props"].get("text", "")) for node in tree["children"] if node["type"] == "text"
    ]


def test_counter_over_real_http_and_websocket() -> None:
    port = free_port()
    base_url = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "zolvane.cli",
            "run",
            str(COUNTER_EXAMPLE),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        wait_for_server(base_url, proc)

        with http_client() as http:
            home = http.get(base_url + "/")
            assert home.status_code == 200
            assert "Zolvane" in home.text

            created = http.post(base_url + "/api/sessions", json={"path": "/"})
            assert created.status_code == 200
            payload = created.json()
            session_id = payload["session_id"]
            assert texts(payload["tree"]) == ["Count: 0"]
            button_id = next(
                node["id"] for node in payload["tree"]["children"] if node["type"] == "button"
            )

            # proxy=None: never route the loopback WebSocket through an
            # environment-configured proxy.
            with websockets_sync.connect(
                f"ws://127.0.0.1:{port}/ws/{session_id}", proxy=None
            ) as ws:
                ws.send(json.dumps({"type": "event", "element_id": button_id, "event": "click"}))
                reply = json.loads(ws.recv())
            assert reply["type"] == "tree"
            assert texts(reply["tree"]) == ["Count: 1"]

            restored = http.get(base_url + f"/api/sessions/{session_id}/tree")
            assert restored.status_code == 200
            assert texts(restored.json()["tree"]) == ["Count: 1"]
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)
