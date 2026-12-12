"""Real-server live checks for Phase 6: boot the actual CLI + uvicorn
in a subprocess and drive it over real HTTP, WebSocket and SSE.

* reconnection — a WebSocket drops mid-session; a fresh socket for the
  same session keeps dispatching with state intact.
* session cap — a real server with ``max_sessions=2`` answers the
  third creation with 503.
* security headers — present on a real HTTP response.
* WebSocket origin check — a cross-origin handshake is refused by the
  real server; a same-origin one connects.
* stream buffer cap — a generator that overruns ``max_stream_chars``
  is stopped, publishes the SSE ``error`` event, and the final tree
  holds exactly the capped buffer.
* concurrent stream cap — with ``max_concurrent_streams=1``, a second
  stream start is refused with an SSE ``error`` event while the first
  stream runs to completion.

This is not a browser test — no browser/Playwright is available in the
development environment (see PROJECT_STATUS.md).
"""

import json
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

httpx = pytest.importorskip("httpx2")
websockets = pytest.importorskip("websockets")
websockets_sync = pytest.importorskip("websockets.sync.client")

REPO_ROOT = Path(__file__).resolve().parents[2]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def http_client() -> Any:
    return httpx.Client(trust_env=False, timeout=10.0)


class Server:
    """A real `zolvane run` subprocess for one app file."""

    def __init__(self, app_file: Path) -> None:
        self.port = free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "zolvane.cli",
                "run",
                str(app_file),
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                output = self.proc.stdout.read() if self.proc.stdout else ""
                raise AssertionError(f"server exited early:\n{output}")
            try:
                with http_client() as http:
                    if http.get(self.base_url + "/health").status_code == 200:
                        return
            except Exception:
                pass
            time.sleep(0.2)
        raise AssertionError("server did not come up in time")

    def stop(self) -> None:
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=10)

    def create_session(self, **extra: Any) -> Any:
        with http_client() as http:
            return http.post(self.base_url + "/api/sessions", json={"path": "/", **extra})

    def get_tree(self, session_id: str) -> dict[str, Any]:
        with http_client() as http:
            response = http.get(self.base_url + f"/api/sessions/{session_id}/tree")
        assert response.status_code == 200
        tree: dict[str, Any] = response.json()["tree"]
        return tree

    def ws(self, session_id: str, **kwargs: Any) -> Any:
        return websockets_sync.connect(
            f"ws://127.0.0.1:{self.port}/ws/{session_id}", proxy=None, **kwargs
        )


def find_node(tree: dict[str, Any], node_type: str, label: str | None = None) -> dict[str, Any]:
    stack = list(tree["children"])
    while stack:
        node = stack.pop()
        if node["type"] == node_type and (label is None or node["props"].get("label") == label):
            return node
        stack.extend(node.get("children", []))
    raise AssertionError(f"no {node_type} node (label={label!r}) in tree")


def texts(tree: dict[str, Any]) -> list[str]:
    found: list[str] = []
    stack = list(tree["children"])
    while stack:
        node = stack.pop()
        if node["type"] == "text":
            found.append(str(node["props"].get("text", "")))
        stack.extend(node.get("children", []))
    return found


def subscribe_sse(
    server: Server, session_id: str, events: list[tuple[str, dict[str, Any]]]
) -> threading.Thread:
    """Collect SSE events until the `refresh` event; run in a thread."""

    def run() -> None:
        with (
            http_client() as http,
            http.stream("GET", server.base_url + f"/api/sessions/{session_id}/events") as response,
        ):
            assert response.status_code == 200
            event_name = ""
            for line in response.iter_lines():
                if line.startswith("event:"):
                    event_name = line.split(":", 1)[1].strip()
                elif line.startswith("data:"):
                    events.append((event_name, json.loads(line.split(":", 1)[1].strip())))
                    if event_name == "refresh":
                        return

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread


# -- Reconnection -------------------------------------------------------------


def test_reconnect_keeps_session_state() -> None:
    server = Server(REPO_ROOT / "examples" / "counter.py")
    try:
        payload = server.create_session().json()
        session_id = payload["session_id"]
        button_id = find_node(payload["tree"], "button")["id"]

        with server.ws(session_id) as ws:
            ws.send(json.dumps({"type": "event", "element_id": button_id, "event": "click"}))
            reply = json.loads(ws.recv())
        assert texts(reply["tree"]) == ["Count: 1"]
        # The socket is now closed (context exit) — the "disconnect".

        # A brand-new socket for the same session: state is intact and
        # dispatch continues where the first connection left off.
        with server.ws(session_id) as ws:
            ws.send(json.dumps({"type": "event", "element_id": button_id, "event": "click"}))
            reply = json.loads(ws.recv())
        assert reply["type"] == "tree"
        assert texts(reply["tree"]) == ["Count: 2"]
        assert texts(server.get_tree(session_id)) == ["Count: 2"]
    finally:
        server.stop()


# -- Session cap + headers + origin check over real HTTP/WS ---------------------


def test_session_cap_and_headers_over_real_http(tmp_path: Path) -> None:
    app_file = tmp_path / "capped.py"
    app_file.write_text(
        "import zolvane as ui\n"
        "app = ui.App(title='Capped', max_sessions=2)\n"
        "@app.page('/')\n"
        "def main(page: ui.Page) -> None:\n"
        "    page.text('hi')\n",
        encoding="utf-8",
    )
    server = Server(app_file)
    try:
        with http_client() as http:
            home = http.get(server.base_url + "/")
        assert home.headers["x-content-type-options"] == "nosniff"
        assert home.headers["referrer-policy"] == "no-referrer"
        assert "default-src 'self'" in home.headers["content-security-policy"]

        assert server.create_session().status_code == 200
        assert server.create_session().status_code == 200
        refused = server.create_session()
        assert refused.status_code == 503
        assert "session limit" in refused.json()["error"]
    finally:
        server.stop()


def test_websocket_origin_check_over_real_websocket() -> None:
    server = Server(REPO_ROOT / "examples" / "counter.py")
    try:
        payload = server.create_session().json()
        session_id = payload["session_id"]
        button_id = find_node(payload["tree"], "button")["id"]

        # Cross-origin handshake: refused before any message flows.
        with (
            pytest.raises(websockets.exceptions.InvalidStatus),
            server.ws(session_id, origin="http://evil.example"),
        ):
            pass

        # Same-origin handshake: connects and dispatches.
        with server.ws(session_id, origin=f"http://127.0.0.1:{server.port}") as ws:
            ws.send(json.dumps({"type": "event", "element_id": button_id, "event": "click"}))
            reply = json.loads(ws.recv())
        assert texts(reply["tree"]) == ["Count: 1"]
    finally:
        server.stop()


# -- Stream limits -------------------------------------------------------------

CAP_APP = """
import time
from collections.abc import Iterator

import zolvane as ui

app = ui.App(title="Capped stream", max_stream_chars=10)


def generate() -> Iterator[str]:
    for word in ["aaaa ", "bbbb ", "cccc ", "dddd "]:
        yield word
        time.sleep(0.02)


@app.page("/")
def main(page: ui.Page) -> None:
    page.stream_output("out")
    page.button("Go", on_click=generate, stream_into="out")
"""


def test_stream_buffer_cap_stops_stream_with_error_event(tmp_path: Path) -> None:
    app_file = tmp_path / "cap_app.py"
    app_file.write_text(CAP_APP, encoding="utf-8")
    server = Server(app_file)
    try:
        payload = server.create_session().json()
        session_id = payload["session_id"]
        button_id = find_node(payload["tree"], "button")["id"]

        events: list[tuple[str, dict[str, Any]]] = []
        thread = subscribe_sse(server, session_id, events)
        time.sleep(0.5)  # let the subscription register before clicking

        with server.ws(session_id) as ws:
            ws.send(json.dumps({"type": "event", "element_id": button_id, "event": "click"}))
            assert json.loads(ws.recv())["type"] == "tree"

        thread.join(timeout=20)
        assert not thread.is_alive(), "never received the refresh event"
        names = [name for name, _ in events]
        error_events = [data for name, data in events if name == "error"]
        assert len(error_events) == 1
        assert error_events[0]["key"] == "out"
        assert "maximum length" in error_events[0]["message"]
        assert "10 characters" in error_events[0]["message"]
        assert names.index("error") < names.index("refresh")

        # The buffer holds exactly the capped text: the first two
        # chunks fit (5 + 5 chars); the third was truncated away.
        tree = server.get_tree(session_id)
        stream_node = find_node(tree, "stream_output")
        assert stream_node["props"]["text"] == "aaaa bbbb "
        assert len(stream_node["props"]["text"]) == 10
    finally:
        server.stop()


CONCURRENCY_APP = """
import time
from collections.abc import Iterator

import zolvane as ui

app = ui.App(title="One at a time", max_concurrent_streams=1)


def slow() -> Iterator[str]:
    for index in range(8):
        yield f"chunk{index} "
        time.sleep(0.2)


def other() -> Iterator[str]:
    yield "other "


@app.page("/")
def main(page: ui.Page) -> None:
    page.stream_output("a")
    page.stream_output("b")
    page.button("Start A", on_click=slow, stream_into="a")
    page.button("Start B", on_click=other, stream_into="b")
"""


def test_concurrent_stream_cap_refuses_second_stream(tmp_path: Path) -> None:
    app_file = tmp_path / "concurrency_app.py"
    app_file.write_text(CONCURRENCY_APP, encoding="utf-8")
    server = Server(app_file)
    try:
        payload = server.create_session().json()
        session_id = payload["session_id"]
        start_a = find_node(payload["tree"], "button", label="Start A")["id"]
        start_b = find_node(payload["tree"], "button", label="Start B")["id"]

        events: list[tuple[str, dict[str, Any]]] = []
        thread = subscribe_sse(server, session_id, events)
        time.sleep(0.5)

        with server.ws(session_id) as ws:
            ws.send(json.dumps({"type": "event", "element_id": start_a, "event": "click"}))
            assert json.loads(ws.recv())["type"] == "tree"
            time.sleep(0.3)  # stream A is now running (8 x 0.2s)
            ws.send(json.dumps({"type": "event", "element_id": start_b, "event": "click"}))
            assert json.loads(ws.recv())["type"] == "tree"

        thread.join(timeout=20)
        assert not thread.is_alive(), "stream A never finished (no refresh)"
        error_events = [data for name, data in events if name == "error"]
        assert len(error_events) == 1
        assert error_events[0]["key"] == "b"
        assert "Too many streams" in error_events[0]["message"]

        # Stream A completed fully; stream B never produced output.
        tree = server.get_tree(session_id)
        node_a = next(
            n
            for n in tree["children"]
            if n["type"] == "stream_output" and n["props"]["stream_key"] == "a"
        )
        node_b = next(
            n
            for n in tree["children"]
            if n["type"] == "stream_output" and n["props"]["stream_key"] == "b"
        )
        assert node_a["props"]["text"] == "".join(f"chunk{i} " for i in range(8))
        assert node_b["props"]["text"] == ""
    finally:
        server.stop()
