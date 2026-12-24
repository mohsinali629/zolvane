"""Integration tests for Phase 4: the protocol-2 patch replies (with a
client-side apply-patch contract check), forms over the WebSocket, the
file-upload endpoints, and the SSE endpoint's 404 behaviour.
"""

import copy
import threading
import time
from typing import Any

import httpx2 as httpx
import pytest
import uvicorn
from starlette.testclient import TestClient

import zolvane as ui
from zolvane.server import create_app


def make_counter_app() -> ui.App:
    app = ui.App(title="Counter")

    @app.page("/")
    def counter(page: ui.Page) -> None:
        count = page.state.get("count", 0)
        page.heading("Counter")
        page.text(f"Count: {count}")

        def increment() -> None:
            page.state["count"] = page.state.get("count", 0) + 1

        page.button("Increment", on_click=increment)

    return app


def create_session(client: TestClient, **extra: Any) -> dict[str, Any]:
    response = client.post("/api/sessions", json={"path": "/", **extra})
    assert response.status_code == 200
    payload: dict[str, Any] = response.json()
    return payload


def apply_patch(tree: dict[str, Any], ops: list[dict[str, Any]]) -> dict[str, Any]:
    """A minimal client-side patch applier, mirroring the frontend's
    applyPatch: the patched tree must equal the server's new tree."""

    def find(nodes: list[dict[str, Any]], node_id: str) -> dict[str, Any] | None:
        for node in nodes:
            if node["id"] == node_id:
                return node
            found = find(node.get("children", []), node_id)
            if found is not None:
                return found
        return None

    def find_slot(nodes: list[dict[str, Any]], node_id: str) -> tuple[list[dict[str, Any]], int]:
        for index, node in enumerate(nodes):
            if node["id"] == node_id:
                return nodes, index
            try:
                return find_slot(node.get("children", []), node_id)
            except AssertionError:
                continue
        raise AssertionError(f"node {node_id} not found")

    result = copy.deepcopy(tree)
    for op in ops:
        if op["op"] == "update_props":
            node = find(result["children"], op["id"])
            assert node is not None
            node["props"].update(op["props"])
        elif op["op"] == "replace":
            siblings, index = find_slot(result["children"], op["id"])
            siblings[index] = op["node"]
        elif op["op"] == "insert":
            if op["parent_id"] == "root":
                siblings = result["children"]
            else:
                parent = find(result["children"], op["parent_id"])
                assert parent is not None
                siblings = parent.setdefault("children", [])
            siblings.insert(op["index"], op["node"])
        elif op["op"] == "remove":
            siblings, index = find_slot(result["children"], op["id"])
            del siblings[index]
        else:  # pragma: no cover - guards the contract itself
            raise AssertionError(f"unknown op {op}")
    return result


# -- protocol negotiation ---------------------------------------------------


def test_protocol1_is_the_default_and_replies_with_trees() -> None:
    client = TestClient(create_app(make_counter_app()))
    payload = create_session(client)
    button_id = next(n["id"] for n in payload["tree"]["children"] if n["type"] == "button")
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        reply = ws.receive_json()
    assert reply["type"] == "tree"
    texts = [n["props"]["text"] for n in reply["tree"]["children"] if n["type"] == "text"]
    assert texts == ["Count: 1"]


def test_protocol2_replies_with_a_patch_that_rebuilds_the_tree() -> None:
    client = TestClient(create_app(make_counter_app()))
    payload = create_session(client, protocol=2)
    button_id = next(n["id"] for n in payload["tree"]["children"] if n["type"] == "button")
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        reply = ws.receive_json()
        assert reply["type"] == "patch"
        assert reply["ops"] == [
            {
                "op": "update_props",
                "id": payload["tree"]["children"][1]["id"],
                "props": {"text": "Count: 1"},
            }
        ]
        patched = apply_patch(payload["tree"], reply["ops"])
        current = client.get(f"/api/sessions/{payload['session_id']}/tree").json()["tree"]
        assert patched == current
        # A second click patches again from the new state.
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        reply = ws.receive_json()
        assert reply["type"] == "patch"
        patched = apply_patch(patched, reply["ops"])
        current = client.get(f"/api/sessions/{payload['session_id']}/tree").json()["tree"]
        assert patched == current


def test_protocol2_falls_back_to_tree_when_patch_is_not_smaller() -> None:
    app = ui.App(title="Morph")

    @app.page("/")
    def morph(page: ui.Page) -> None:
        if page.state.get("many"):
            for index in range(30):
                page.text(f"Line {index} of a much bigger tree")
        else:
            page.text("small")

        def grow() -> None:
            page.state["many"] = True

        page.button("Grow", on_click=grow)

    client = TestClient(create_app(app))
    payload = create_session(client, protocol=2)
    button_id = next(n["id"] for n in payload["tree"]["children"] if n["type"] == "button")
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        reply = ws.receive_json()
    # 30 inserts of full nodes are bigger than the tree itself -> tree reply.
    assert reply["type"] == "tree"
    assert len(reply["tree"]["children"]) == 31


def test_invalid_protocol_is_400() -> None:
    client = TestClient(create_app(make_counter_app()))
    response = client.post("/api/sessions", json={"path": "/", "protocol": 4})
    assert response.status_code == 400
    response = client.post("/api/sessions", json={"path": "/", "protocol": "2"})
    assert response.status_code == 400


def test_protocol_must_be_exactly_int_1_2_or_3() -> None:
    """Review fix (nit): 2.0 equals 2 and True is an int subclass, but
    neither is the int 1, 2 or 3 — both must be rejected with 400."""
    client = TestClient(create_app(make_counter_app()))
    response = client.post("/api/sessions", json={"path": "/", "protocol": 2.0})
    assert response.status_code == 400
    response = client.post("/api/sessions", json={"path": "/", "protocol": True})
    assert response.status_code == 400
    # The exact ints still work (3 = patch replies + stream deltas).
    assert create_session(client, protocol=3)["session_id"]
    assert create_session(client, protocol=2)["session_id"]
    assert create_session(client, protocol=1)["session_id"]


# -- forms over the wire ------------------------------------------------------


def test_form_submit_round_trip_over_websocket() -> None:
    calls: list[str] = []
    app = ui.App(title="Form")

    @app.page("/")
    def signup(page: ui.Page) -> None:
        def submit() -> None:
            calls.append("submit")
            page.state["done"] = True

        with page.form(on_submit=submit):
            page.text_input("Name", validate=ui.validators.required(), key="name")
            page.text_input("Email", validate=ui.validators.email(), key="email")
            page.submit_button("Sign up", key="go")
        if page.state.get("done"):
            page.text("Done")

    client = TestClient(create_app(app))
    payload = create_session(client)
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_json(
            {
                "type": "event",
                "element_id": "key-go",
                "event": "submit",
                "values": {"key-name": "", "key-email": "nope"},
            }
        )
        reply = ws.receive_json()
        assert reply["type"] == "tree"
        form_node = next(n for n in reply["tree"]["children"] if n["type"] == "form")
        fields = {child["id"]: child for child in form_node["children"]}
        assert fields["key-name"]["props"]["error"] == "This field is required"
        assert fields["key-email"]["props"]["error"] == "Enter a valid email address"
        assert calls == []

        ws.send_json(
            {
                "type": "event",
                "element_id": "key-go",
                "event": "submit",
                "values": {"key-name": "Ada", "key-email": "ada@example.com"},
            }
        )
        reply = ws.receive_json()
        assert calls == ["submit"]
        texts = [n["props"].get("text") for n in reply["tree"]["children"] if n["type"] == "text"]
        assert "Done" in texts


# -- file upload ----------------------------------------------------------------


def make_upload_app(captured: dict[str, Any], max_bytes: int = 100) -> ui.App:
    app = ui.App(title="Upload")

    @app.page("/")
    def main(page: ui.Page) -> None:
        captured["uploaded"] = page.file_upload(
            "Pick a .txt file", accept=".txt", max_bytes=max_bytes, key="file"
        )

    return app


def test_upload_round_trip() -> None:
    captured: dict[str, Any] = {}
    client = TestClient(create_app(make_upload_app(captured)))
    payload = create_session(client)
    response = client.post(
        f"/api/sessions/{payload['session_id']}/upload",
        files={"file": ("hello.txt", b"hello world", "text/plain")},
        data={"element_id": "key-file"},
    )
    assert response.status_code == 200
    assert response.json()["file"] == {
        "name": "hello.txt",
        "size": 11,
        "content_type": "text/plain",
    }
    uploaded = captured["uploaded"]
    assert uploaded is not None
    assert uploaded.read() == b"hello world"
    assert uploaded.text() == "hello world"
    tree = client.get(f"/api/sessions/{payload['session_id']}/tree").json()["tree"]
    node = next(n for n in tree["children"] if n["type"] == "file_upload")
    assert node["props"]["value"]["name"] == "hello.txt"

    # The follow-up change event runs on_change through normal dispatch.
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_json(
            {"type": "event", "element_id": "key-file", "event": "change", "value": "hello.txt"}
        )
        reply = ws.receive_json()
    assert reply["type"] == "tree"


def test_upload_too_large_is_413() -> None:
    captured: dict[str, Any] = {}
    client = TestClient(create_app(make_upload_app(captured, max_bytes=5)))
    payload = create_session(client)
    response = client.post(
        f"/api/sessions/{payload['session_id']}/upload",
        files={"file": ("big.txt", b"0123456789", "text/plain")},
        data={"element_id": "key-file"},
    )
    assert response.status_code == 413
    assert captured["uploaded"] is None


def test_upload_oversize_content_length_rejected_before_parsing() -> None:
    """Review fix S2, layer 1: a body whose Content-Length exceeds the
    element's max_bytes + 64 KB overhead allowance is rejected 413
    BEFORE parsing — proven with a SMALL file (which the post-read
    check alone would accept) padded by a huge extra form field."""
    captured: dict[str, Any] = {}
    client = TestClient(create_app(make_upload_app(captured, max_bytes=100)))
    payload = create_session(client)
    response = client.post(
        f"/api/sessions/{payload['session_id']}/upload",
        files={"file": ("hello.txt", b"hello world", "text/plain")},
        data={"element_id": "key-file", "pad": "x" * 200_000},
        params={"element_id": "key-file"},
    )
    assert response.status_code == 413
    assert captured["uploaded"] is None


def test_upload_oversize_content_length_without_query_param_is_413() -> None:
    """Layer 1 also applies without the query parameter, using the
    largest max_bytes among the session's upload elements."""
    captured: dict[str, Any] = {}
    client = TestClient(create_app(make_upload_app(captured, max_bytes=100)))
    payload = create_session(client)
    response = client.post(
        f"/api/sessions/{payload['session_id']}/upload",
        files={"file": ("big.txt", b"x" * 200_000, "text/plain")},
        data={"element_id": "key-file"},
    )
    assert response.status_code == 413
    assert captured["uploaded"] is None


def test_upload_normal_size_still_works_with_query_param() -> None:
    """The frontend now sends element_id as a query parameter too;
    a normal upload through that path must still succeed."""
    captured: dict[str, Any] = {}
    client = TestClient(create_app(make_upload_app(captured, max_bytes=100)))
    payload = create_session(client)
    response = client.post(
        f"/api/sessions/{payload['session_id']}/upload",
        files={"file": ("hello.txt", b"hello world", "text/plain")},
        data={"element_id": "key-file"},
        params={"element_id": "key-file"},
    )
    assert response.status_code == 200
    assert captured["uploaded"] is not None
    assert captured["uploaded"].read() == b"hello world"


def test_upload_unknown_session_is_404() -> None:
    captured: dict[str, Any] = {}
    client = TestClient(create_app(make_upload_app(captured)))
    response = client.post(
        "/api/sessions/nope/upload",
        files={"file": ("a.txt", b"a", "text/plain")},
        data={"element_id": "key-file"},
    )
    assert response.status_code == 404


def test_upload_wrong_element_and_wrong_type_are_400() -> None:
    captured: dict[str, Any] = {}
    client = TestClient(create_app(make_upload_app(captured)))
    payload = create_session(client)
    response = client.post(
        f"/api/sessions/{payload['session_id']}/upload",
        files={"file": ("a.txt", b"a", "text/plain")},
        data={"element_id": "el-999"},
    )
    assert response.status_code == 400
    response = client.post(
        f"/api/sessions/{payload['session_id']}/upload",
        files={"file": ("a.png", b"\x89PNG", "image/png")},
        data={"element_id": "key-file"},
    )
    assert response.status_code == 400


def test_change_event_without_upload_is_an_error() -> None:
    captured: dict[str, Any] = {}
    client = TestClient(create_app(make_upload_app(captured)))
    payload = create_session(client)
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_json(
            {"type": "event", "element_id": "key-file", "event": "change", "value": "ghost.txt"}
        )
        reply = ws.receive_json()
    assert reply["type"] == "error"
    assert "no file has been uploaded" in reply["message"]


# -- SSE -------------------------------------------------------------------------


def test_sse_unknown_session_is_404_before_streaming() -> None:
    client = TestClient(create_app(make_counter_app()))
    response = client.get("/api/sessions/nope/events")
    assert response.status_code == 404


def test_sse_known_session_opens_an_event_stream() -> None:
    # This test drives a real server instead of TestClient.stream:
    # on Python 3.10 the resolved Starlette version (1.7.x — newer
    # Starlette requires a newer Python) has a test transport that
    # blocks forever when entering a stream over an infinite SSE
    # response. The application itself serves SSE correctly on 3.10
    # (the real-server e2e tests prove the endpoint on every
    # version); only the test harness hangs, so the harness is what
    # changes here.
    config = uvicorn.Config(
        create_app(make_counter_app()), host="127.0.0.1", port=0, log_level="error"
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        while not server.started:
            time.sleep(0.01)
        port = server.servers[0].sockets[0].getsockname()[1]
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=10) as http:
            payload = http.post("/api/sessions", json={"path": "/"}).json()
            with http.stream("GET", f"/api/sessions/{payload['session_id']}/events") as response:
                assert response.status_code == 200
                assert response.headers["content-type"].startswith("text/event-stream")
    finally:
        server.should_exit = True
        thread.join(timeout=10)


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
