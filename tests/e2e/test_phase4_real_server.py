"""Real-server live checks for Phase 4: boot the actual CLI + uvicorn in
a subprocess and drive the Phase 4 examples over real HTTP, WebSocket
and SSE connections.

* streaming.py — subscribe to SSE, click Generate over WS, assert the
  chunks arrive in order and the final tree holds the full text.
* form.py — submit invalid data over WS (errors on the right nodes,
  on_submit NOT called), fix it, submit again (success).
* upload.py — POST a small text file, assert the tree shows its
  metadata and the server-side preview of its exact bytes.
* counter.py — a protocol-2 session gets a patch reply; a protocol-1
  session still gets a full tree.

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
websockets_sync = pytest.importorskip("websockets.sync.client")

REPO_ROOT = Path(__file__).resolve().parents[2]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def http_client() -> Any:
    # trust_env=False: dev sandboxes may export *_proxy variables that
    # must not intercept loopback traffic to the test server.
    return httpx.Client(trust_env=False, timeout=10.0)


class Server:
    def __init__(self, example: str) -> None:
        self.port = free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "zolvane.cli",
                "run",
                str(REPO_ROOT / "examples" / example),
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
                    if http.get(self.base_url + "/").status_code == 200:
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

    def create_session(self, **extra: Any) -> dict[str, Any]:
        with http_client() as http:
            response = http.post(self.base_url + "/api/sessions", json={"path": "/", **extra})
        assert response.status_code == 200
        payload: dict[str, Any] = response.json()
        return payload

    def get_tree(self, session_id: str) -> dict[str, Any]:
        with http_client() as http:
            response = http.get(self.base_url + f"/api/sessions/{session_id}/tree")
        assert response.status_code == 200
        tree: dict[str, Any] = response.json()["tree"]
        return tree

    def ws(self, session_id: str) -> Any:
        return websockets_sync.connect(f"ws://127.0.0.1:{self.port}/ws/{session_id}", proxy=None)


def find_node(tree: dict[str, Any], node_type: str) -> dict[str, Any]:
    stack = list(tree["children"])
    while stack:
        node = stack.pop()
        if node["type"] == node_type:
            return node
        stack.extend(node.get("children", []))
    raise AssertionError(f"no {node_type} node in tree")


def texts(tree: dict[str, Any]) -> list[str]:
    found: list[str] = []
    stack = list(tree["children"])
    while stack:
        node = stack.pop()
        if node["type"] == "text":
            found.append(str(node["props"].get("text", "")))
        stack.extend(node.get("children", []))
    return found


EXPECTED_ANSWER = (
    "Zolvane streams tokens from a Python generator straight into the "
    "page, one word at a time, while the event loop stays free."
)


def test_streaming_example_over_sse_and_websocket() -> None:
    server = Server("streaming.py")
    try:
        payload = server.create_session()
        session_id = payload["session_id"]
        button_id = find_node(payload["tree"], "button")["id"]

        events: list[tuple[str, dict[str, Any]]] = []
        errors: list[BaseException] = []

        def subscribe() -> None:
            try:
                with (
                    http_client() as http,
                    http.stream(
                        "GET", server.base_url + f"/api/sessions/{session_id}/events"
                    ) as response,
                ):
                    assert response.status_code == 200
                    event_name = ""
                    for line in response.iter_lines():
                        if line.startswith("event:"):
                            event_name = line.split(":", 1)[1].strip()
                        elif line.startswith("data:"):
                            data = json.loads(line.split(":", 1)[1].strip())
                            events.append((event_name, data))
                            if event_name == "refresh":
                                return
            except BaseException as exc:  # surfaced by the main thread
                errors.append(exc)

        thread = threading.Thread(target=subscribe, daemon=True)
        thread.start()
        time.sleep(0.5)  # let the subscription register before clicking

        with server.ws(session_id) as ws:
            ws.send(json.dumps({"type": "event", "element_id": button_id, "event": "click"}))
            reply = json.loads(ws.recv())
        assert reply["type"] == "tree"  # the click reply is immediate

        thread.join(timeout=20)
        assert not errors, f"SSE subscriber failed: {errors}"
        assert not thread.is_alive(), "never received the refresh event"

        stream_events = [data for name, data in events if name == "stream"]
        refresh_events = [data for name, data in events if name == "refresh"]
        assert refresh_events, "no refresh event after the stream finished"
        chunks = [data["chunk"] for data in stream_events]
        # M2b batching: chunks may coalesce into fewer frames (the
        # example yields a word every 50 ms, the batch window), so
        # the contract is the concatenation, not one frame per word.
        assert "".join(chunks) == EXPECTED_ANSWER + " "
        assert len(chunks) <= len(EXPECTED_ANSWER.split())
        # Each event's "text" is the full accumulated buffer so far:
        # a growing prefix of the final text.
        texts_so_far = [data["text"] for data in stream_events]
        assert all((EXPECTED_ANSWER + " ").startswith(text) for text in texts_so_far)
        assert texts_so_far == sorted(texts_so_far, key=len)
        assert stream_events[-1]["text"] == EXPECTED_ANSWER + " "
        assert all(data["key"] == "answer" for data in stream_events)

        final_tree = server.get_tree(session_id)
        stream_node = find_node(final_tree, "stream_output")
        assert stream_node["props"]["text"] == EXPECTED_ANSWER + " "
    finally:
        server.stop()


FAILING_STREAM_APP = """
from collections.abc import Iterator

import zolvane as ui

app = ui.App(title="Failing stream")


def generate() -> Iterator[str]:
    yield "partial "
    yield "text "
    raise RuntimeError("boom-marker")


@app.page("/")
def main(page: ui.Page) -> None:
    page.stream_output("out")
    page.button("Generate", on_click=generate, stream_into="out")
    count = page.state.get("count", 0)
    page.text(f"Count: {count}")

    def increment() -> None:
        page.state["count"] = page.state.get("count", 0) + 1

    page.button("Increment", on_click=increment)
"""


def test_streaming_generator_failure_publishes_sse_error_and_session_survives(
    tmp_path: Any,
) -> None:
    """Review fix S4: a generator that raises after two chunks must
    produce an SSE `error` event (generic message, no traceback) after
    the stream events, and the session must keep dispatching."""
    app_file = tmp_path / "failing_stream.py"
    app_file.write_text(FAILING_STREAM_APP, encoding="utf-8")
    port = free_port()
    base_url = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "zolvane.cli",
            "run",
            str(app_file),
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
        deadline = time.monotonic() + 30.0
        while True:
            if proc.poll() is not None:
                output = proc.stdout.read() if proc.stdout else ""
                raise AssertionError(f"server exited early:\n{output}")
            try:
                with http_client() as http:
                    if http.get(base_url + "/").status_code == 200:
                        break
            except Exception:
                pass
            assert time.monotonic() < deadline, "server did not come up in time"
            time.sleep(0.2)

        with http_client() as http:
            created = http.post(base_url + "/api/sessions", json={"path": "/"})
        assert created.status_code == 200
        session_id = created.json()["session_id"]
        tree = created.json()["tree"]
        buttons = {n["props"]["label"]: n["id"] for n in tree["children"] if n["type"] == "button"}

        events: list[tuple[str, dict[str, Any]]] = []
        errors: list[BaseException] = []

        def subscribe() -> None:
            try:
                with (
                    http_client() as http,
                    http.stream("GET", base_url + f"/api/sessions/{session_id}/events") as resp,
                ):
                    assert resp.status_code == 200
                    event_name = ""
                    for line in resp.iter_lines():
                        if line.startswith("event:"):
                            event_name = line.split(":", 1)[1].strip()
                        elif line.startswith("data:"):
                            data = json.loads(line.split(":", 1)[1].strip())
                            events.append((event_name, data))
                            if event_name == "refresh":
                                return
            except BaseException as exc:  # surfaced by the main thread
                errors.append(exc)

        thread = threading.Thread(target=subscribe, daemon=True)
        thread.start()
        time.sleep(0.5)  # let the subscription register before clicking

        with websockets_sync.connect(f"ws://127.0.0.1:{port}/ws/{session_id}", proxy=None) as ws:
            ws.send(
                json.dumps({"type": "event", "element_id": buttons["Generate"], "event": "click"})
            )
            reply = json.loads(ws.recv())
            assert reply["type"] == "tree"  # click reply is immediate

            thread.join(timeout=20)
            assert not errors, f"SSE subscriber failed: {errors}"
            assert not thread.is_alive(), "never received the refresh event"

            names = [name for name, _ in events]
            stream_events = [data for name, data in events if name == "stream"]
            error_events = [data for name, data in events if name == "error"]
            # M2b batching may coalesce the two chunks into one
            # frame; the joined delta is the contract.
            assert "".join(data["chunk"] for data in stream_events) == "partial text "
            assert stream_events[-1]["text"] == "partial text "
            assert len(error_events) == 1
            # The error arrives after the stream events it terminates.
            assert names.index("error") > names.index("stream")
            assert error_events[0]["key"] == "out"
            assert "failed" in error_events[0]["message"]
            # Generic message only: no traceback / exception text leaks.
            assert "boom-marker" not in json.dumps(events)
            assert "RuntimeError" not in json.dumps(events)

            # The session is still usable: a normal event dispatches.
            ws.send(
                json.dumps({"type": "event", "element_id": buttons["Increment"], "event": "click"})
            )
            reply = json.loads(ws.recv())
            assert reply["type"] == "tree"
            assert "Count: 1" in texts(reply["tree"])
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)


def test_form_example_validation_round_trip() -> None:
    server = Server("form.py")
    try:
        payload = server.create_session()
        session_id = payload["session_id"]
        form = find_node(payload["tree"], "form")
        fields = {child["type"]: child for child in form["children"]}
        name_id = fields["text_input"]["id"]
        # Both text inputs are text_input; distinguish by order in the form.
        text_inputs = [c for c in form["children"] if c["type"] == "text_input"]
        name_id, email_id = text_inputs[0]["id"], text_inputs[1]["id"]
        submit_id = fields["submit_button"]["id"]

        with server.ws(session_id) as ws:
            ws.send(
                json.dumps(
                    {
                        "type": "event",
                        "element_id": submit_id,
                        "event": "submit",
                        "values": {name_id: "", email_id: "not-an-email"},
                    }
                )
            )
            reply = json.loads(ws.recv())
            assert reply["type"] == "tree"
            form = find_node(reply["tree"], "form")
            by_id = {child["id"]: child for child in form["children"]}
            assert by_id[name_id]["props"]["error"] == "This field is required"
            assert by_id[email_id]["props"]["error"] == "Enter a valid email address"
            # on_submit did NOT run: no success toast, no summary text.
            assert reply["effects"] == []
            assert not any("Welcome" in text for text in texts(reply["tree"]))

            ws.send(
                json.dumps(
                    {
                        "type": "event",
                        "element_id": submit_id,
                        "event": "submit",
                        "values": {name_id: "Ada", email_id: "ada@example.com"},
                    }
                )
            )
            reply = json.loads(ws.recv())
            assert reply["type"] == "tree"
            assert reply["effects"] == [
                {"type": "toast", "message": "Signed up successfully.", "variant": "success"}
            ]
            assert any(
                text == "Welcome, Ada! (ada@example.com), age 18." for text in texts(reply["tree"])
            )
    finally:
        server.stop()


def test_upload_example_round_trip() -> None:
    server = Server("upload.py")
    try:
        payload = server.create_session()
        session_id = payload["session_id"]
        upload_id = find_node(payload["tree"], "file_upload")["id"]
        content = b"hello zolvane upload"
        with http_client() as http:
            response = http.post(
                server.base_url + f"/api/sessions/{session_id}/upload",
                files={"file": ("notes.txt", content, "text/plain")},
                data={"element_id": upload_id},
            )
        assert response.status_code == 200
        assert response.json()["file"]["name"] == "notes.txt"
        assert response.json()["file"]["size"] == len(content)

        tree = server.get_tree(session_id)
        shown = texts(tree)
        assert f"notes.txt — {len(content)} bytes (text/plain)" in shown
        # The preview is produced server-side from the UploadedFile's
        # bytes, so it proves the stored object matches what was sent.
        assert f"First characters: {content.decode()!r}" in shown
    finally:
        server.stop()


def test_counter_protocol2_patch_and_protocol1_tree() -> None:
    server = Server("counter.py")
    try:
        payload2 = server.create_session(protocol=2)
        button_id = find_node(payload2["tree"], "button")["id"]
        with server.ws(payload2["session_id"]) as ws:
            ws.send(json.dumps({"type": "event", "element_id": button_id, "event": "click"}))
            reply = json.loads(ws.recv())
        assert reply["type"] == "patch"
        assert len(reply["ops"]) == 1
        assert reply["ops"][0]["op"] == "update_props"
        assert reply["ops"][0]["props"] == {"text": "Count: 1"}

        payload1 = server.create_session()
        with server.ws(payload1["session_id"]) as ws:
            ws.send(json.dumps({"type": "event", "element_id": button_id, "event": "click"}))
            reply = json.loads(ws.recv())
        assert reply["type"] == "tree"
        assert texts(reply["tree"]) == ["Count: 1"]
    finally:
        server.stop()
