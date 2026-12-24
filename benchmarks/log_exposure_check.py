"""M0-lite log-exposure check — do session IDs land in server logs?

Development-only. Starts the real CLI server on the Project Inbox
example, then makes the requests a browser makes — session creation,
tree fetch, upload POST, SSE events, WebSocket connect + click —
using (a) the real ID of the throwaway test session it created and
(b) a known synthetic ID that was never issued. Captures everything
the server prints (uvicorn access log + app logs) and reports every
line containing either ID, with the ID itself replaced by a marker
so this script's own output is safe to paste into a report.

Session IDs are bearer credentials (possession = access), so any
appearance in logs is an exposure, not a curiosity. M0-lite
confirmed the exposure in uvicorn's default access log; M1b fixed
it with a redaction filter installed by ``create_app`` (see
``src/zolvane/_log_redaction.py``). This script now gates on the
fixed state.

Boundary: it inspects only logs the framework controls (uvicorn
access/error + app logger, as printed by the CLI server). A reverse
proxy's own access log still sees the raw path; that stays a
documented boundary (docs/THREAT_MODEL.md), not something this
check can see or claim fixed.

Usage (from the repository root, dev environment installed)::

    python benchmarks/log_exposure_check.py

Exit code 0 when neither ID appears in the captured log, 1 if the
exposure regresses.
"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = REPO_ROOT / "examples" / "project_inbox.py"
SYNTHETIC_ID = "synthetic-test-session-id-0001"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def main() -> int:
    import httpx2 as httpx
    from websockets.sync.client import connect

    port = free_port()
    base = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "zolvane.cli",
            "run",
            str(EXAMPLE),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    statuses: list[tuple[str, int | str]] = []
    session_id = ""
    try:
        http = httpx.Client(trust_env=False, timeout=10.0)
        deadline = time.monotonic() + 60.0
        while True:
            if proc.poll() is not None:
                raise RuntimeError("server exited early")
            try:
                if http.get(base + "/health").status_code == 200:
                    break
            except Exception:
                pass
            if time.monotonic() > deadline:
                raise RuntimeError("server did not come up in time")
            time.sleep(0.2)

        created = http.post(base + "/api/sessions", json={"path": "/"})
        statuses.append(("POST /api/sessions (create)", created.status_code))
        session_id = created.json()["session_id"]

        for label, url in (
            ("GET tree (real test ID)", f"{base}/api/sessions/{session_id}/tree"),
            ("GET tree (synthetic ID)", f"{base}/api/sessions/{SYNTHETIC_ID}/tree"),
        ):
            statuses.append((label, http.get(url).status_code))

        upload = http.post(
            f"{base}/api/sessions/{session_id}/upload",
            files={"file": ("probe.txt", b"synthetic probe", "text/plain")},
            data={"element_id": "key-nonexistent"},
        )
        statuses.append(("POST upload (real test ID)", upload.status_code))

        # SSE: open the stream, read whatever arrives briefly, close.
        try:
            with http.stream(
                "GET", f"{base}/api/sessions/{session_id}/events", timeout=3.0
            ) as response:
                statuses.append(("GET events/SSE (real test ID)", response.status_code))
                next(response.iter_bytes(), b"")
        except Exception:
            pass  # a read timeout closing the stream is expected
        statuses.append(
            (
                "GET events/SSE (synthetic ID)",
                http.get(f"{base}/api/sessions/{SYNTHETIC_ID}/events").status_code,
            )
        )

        with connect(f"ws://127.0.0.1:{port}/ws/{session_id}", proxy=None) as ws:
            ws.send(json.dumps({"type": "event", "element_id": "key-project-p1", "event": "click"}))
            reply = json.loads(ws.recv())
            statuses.append(("WS connect+click (real test ID)", reply["type"]))
        try:
            with connect(f"ws://127.0.0.1:{port}/ws/{SYNTHETIC_ID}", proxy=None) as ws:
                statuses.append(("WS connect (synthetic ID)", json.loads(ws.recv())["type"]))
        except Exception as exc:
            statuses.append(("WS connect (synthetic ID)", f"closed ({type(exc).__name__})"))
        http.close()
        time.sleep(0.5)  # let access-log lines flush
    finally:
        proc.terminate()
        try:
            output, _ = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            output, _ = proc.communicate(timeout=10)

    print("Requests made:")
    for label, status in statuses:
        print(f"  {label}: {status}")
    print(f"\nServer output: {len(output.splitlines())} lines captured")
    exposed = False
    for label, needle in (("real test session ID", session_id), ("synthetic ID", SYNTHETIC_ID)):
        hits = [line for line in output.splitlines() if needle and needle in line]
        exposed = exposed or bool(hits)
        print(f"\n{label}: appears in {len(hits)} log line(s)")
        for line in hits:
            print(f"  {line.replace(needle, '<SESSION_ID>')}")
    redacted = [line for line in output.splitlines() if "<redacted>" in line]
    print(f"\nRedacted access-log lines (utility preserved): {len(redacted)}")
    for line in redacted:
        print(f"  {line}")
    print(
        "\nFAIL: session ID exposure in framework logs"
        if exposed
        else "\nOK: no session ID in framework logs"
    )
    return 1 if exposed else 0


if __name__ == "__main__":
    raise SystemExit(main())
