"""M1b regression: real CLI server logs carry no session ids.

Spawns ``zolvane run`` on the Project Inbox example and makes the
requests a browser makes — tree, upload, SSE events, WebSocket —
with the real throwaway session id and a synthetic never-issued id.
Asserts neither id appears in the captured server output, and that
the access log keeps its utility: method, redacted route, status.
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
EXAMPLE = REPO_ROOT / "examples" / "project_inbox.py"
SYNTHETIC_ID = "synthetic-test-session-id-0001"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_cli_server_logs_redact_session_ids() -> None:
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
    session_id = ""
    try:
        http: Any = httpx.Client(trust_env=False, timeout=10.0)
        deadline = time.monotonic() + 60.0
        while True:
            if proc.poll() is not None:
                raise AssertionError("server exited early")
            try:
                if http.get(base + "/health").status_code == 200:
                    break
            except Exception:
                pass
            if time.monotonic() > deadline:
                raise AssertionError("server did not come up in time")
            time.sleep(0.2)

        created = http.post(base + "/api/sessions", json={"path": "/"})
        assert created.status_code == 200
        session_id = created.json()["session_id"]

        assert http.get(f"{base}/api/sessions/{session_id}/tree").status_code == 200
        assert http.get(f"{base}/api/sessions/{SYNTHETIC_ID}/tree").status_code == 404
        upload = http.post(
            f"{base}/api/sessions/{session_id}/upload",
            files={"file": ("probe.txt", b"synthetic probe", "text/plain")},
            data={"element_id": "key-nonexistent"},
        )
        assert upload.status_code == 400
        assert http.get(f"{base}/api/sessions/{SYNTHETIC_ID}/events").status_code == 404
        try:
            with http.stream(
                "GET", f"{base}/api/sessions/{session_id}/events", timeout=3.0
            ) as response:
                assert response.status_code == 200
                next(response.iter_bytes(), b"")
        except Exception:
            pass  # read timeout closing the SSE stream is expected

        with websockets_sync.connect(f"ws://127.0.0.1:{port}/ws/{session_id}", proxy=None) as ws:
            ws.send(json.dumps({"type": "event", "element_id": "key-project-p1", "event": "click"}))
            assert json.loads(ws.recv())["type"] == "tree"
        try:
            with websockets_sync.connect(
                f"ws://127.0.0.1:{port}/ws/{SYNTHETIC_ID}", proxy=None
            ) as ws:
                assert json.loads(ws.recv())["type"] == "error"
        except Exception:
            pass  # a close instead of an error frame is also fine here
        try:
            # Query-string probe (reviewer finding): the id must stay
            # redacted even when a query follows it in the log line.
            with websockets_sync.connect(
                f"ws://127.0.0.1:{port}/ws/{SYNTHETIC_ID}?x=1", proxy=None
            ) as ws:
                assert json.loads(ws.recv())["type"] == "error"
        except Exception:
            pass  # a close instead of an error frame is also fine here
        http.close()
        time.sleep(0.5)  # let access-log lines flush
    finally:
        proc.terminate()
        try:
            output, _ = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            output, _ = proc.communicate(timeout=10)

    assert session_id and session_id not in output
    assert SYNTHETIC_ID not in output
    # Utility preserved: method, redacted route and status remain.
    assert '"GET /api/sessions/<redacted>/tree HTTP/1.1" 200' in output
    assert '"POST /api/sessions/<redacted>/upload HTTP/1.1" 400' in output
    assert '"GET /api/sessions/<redacted>/events HTTP/1.1" 200' in output
    assert '"WebSocket /ws/<redacted>" [accepted]' in output
