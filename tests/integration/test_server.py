"""Integration tests against the Starlette app via TestClient.

The headline test is session isolation: an event fired in one session must
never change another session's state or tree.
"""

import time
from typing import Any

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import zolvane as ui
from zolvane.server import create_app
from zolvane.session import SessionStore


def make_counter_app() -> ui.App:
    app = ui.App(title="Counter")

    @app.page("/")
    def counter(page: ui.Page) -> None:
        count = page.state.get("count", 0)
        page.heading("Counter")
        page.text(f"Count: {count}")

        def increment() -> None:
            page.state["count"] = count + 1

        page.button("Increment", on_click=increment)

    return app


def make_greeting_app() -> ui.App:
    app = ui.App(title="Greeting")

    @app.page("/")
    def greeting(page: ui.Page) -> None:
        page.heading("Greeting")
        name = page.text_input("Your name", value="")

        def say_hello() -> None:
            page.state["greeting"] = f"Hello, {name.strip()}!"

        page.button("Say hello", on_click=say_hello)
        message = page.state.get("greeting")
        if message:
            page.text(str(message))

    return app


def texts(tree: dict[str, Any]) -> list[str]:
    return [
        str(node["props"].get("text", "")) for node in tree["children"] if node["type"] == "text"
    ]


def element_id(tree: dict[str, Any], node_type: str) -> str:
    for node in tree["children"]:
        if node["type"] == node_type:
            return str(node["id"])
    raise AssertionError(f"no {node_type} node in tree")


def create_session(client: TestClient, path: str = "/") -> dict[str, Any]:
    response = client.post("/api/sessions", json={"path": path})
    assert response.status_code == 200
    payload: dict[str, Any] = response.json()
    return payload


def test_create_session_returns_tree() -> None:
    client = TestClient(create_app(make_counter_app()))
    payload = create_session(client)
    assert payload["session_id"]
    tree = payload["tree"]
    assert [node["type"] for node in tree["children"]] == ["heading", "text", "button"]
    assert texts(tree) == ["Count: 0"]


def test_create_session_unknown_path_is_404() -> None:
    client = TestClient(create_app(make_counter_app()))
    response = client.post("/api/sessions", json={"path": "/missing"})
    assert response.status_code == 404


def test_create_session_bad_body_is_400() -> None:
    client = TestClient(create_app(make_counter_app()))
    response = client.post("/api/sessions", json={"path": 42})
    assert response.status_code == 400
    response = client.post(
        "/api/sessions", content="[1, 2]", headers={"content-type": "application/json"}
    )
    assert response.status_code == 400


def test_get_tree_round_trip_and_unknown_session() -> None:
    client = TestClient(create_app(make_counter_app()))
    payload = create_session(client)
    response = client.get(f"/api/sessions/{payload['session_id']}/tree")
    assert response.status_code == 200
    assert response.json()["tree"] == payload["tree"]
    assert client.get("/api/sessions/nope/tree").status_code == 404


def test_click_event_increments_counter() -> None:
    client = TestClient(create_app(make_counter_app()))
    payload = create_session(client)
    button_id = element_id(payload["tree"], "button")
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        reply = ws.receive_json()
        assert reply["type"] == "tree"
        assert texts(reply["tree"]) == ["Count: 1"]
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        reply = ws.receive_json()
        assert texts(reply["tree"]) == ["Count: 2"]


def test_sessions_are_isolated() -> None:
    """HEADLINE: events in session A never affect session B."""
    client = TestClient(create_app(make_counter_app()))
    session_a = create_session(client)
    session_b = create_session(client)
    assert session_a["session_id"] != session_b["session_id"]
    button_id = element_id(session_a["tree"], "button")

    with client.websocket_connect(f"/ws/{session_a['session_id']}") as ws:
        for _ in range(3):
            ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
            reply = ws.receive_json()
    assert texts(reply["tree"]) == ["Count: 3"]

    # Session B is untouched, over HTTP and over its own WebSocket.
    tree_b = client.get(f"/api/sessions/{session_b['session_id']}/tree").json()["tree"]
    assert texts(tree_b) == ["Count: 0"]
    with client.websocket_connect(f"/ws/{session_b['session_id']}") as ws:
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        reply_b = ws.receive_json()
    assert texts(reply_b["tree"]) == ["Count: 1"]

    # And A still holds its own count afterwards.
    tree_a = client.get(f"/api/sessions/{session_a['session_id']}/tree").json()["tree"]
    assert texts(tree_a) == ["Count: 3"]


def test_text_input_change_round_trip() -> None:
    client = TestClient(create_app(make_greeting_app()))
    payload = create_session(client)
    input_id = element_id(payload["tree"], "text_input")
    button_id = element_id(payload["tree"], "button")
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_json({"type": "event", "element_id": input_id, "event": "change", "value": "Ada"})
        reply = ws.receive_json()
        assert reply["type"] == "tree"
        input_node = next(n for n in reply["tree"]["children"] if n["type"] == "text_input")
        assert input_node["props"]["value"] == "Ada"
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        reply = ws.receive_json()
        assert texts(reply["tree"]) == ["Hello, Ada!"]


def test_unknown_session_websocket_gets_error() -> None:
    client = TestClient(create_app(make_counter_app()))
    with client.websocket_connect("/ws/does-not-exist") as ws:
        reply = ws.receive_json()
    assert reply["type"] == "error"
    assert "unknown session" in reply["message"]


def test_malformed_messages_get_error_and_connection_survives() -> None:
    client = TestClient(create_app(make_counter_app()))
    payload = create_session(client)
    button_id = element_id(payload["tree"], "button")
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_text("this is not json")
        assert ws.receive_json()["type"] == "error"
        ws.send_json({"type": "event", "element_id": button_id, "event": "hover"})
        assert ws.receive_json()["type"] == "error"
        ws.send_json({"type": "event", "element_id": "el-999", "event": "click"})
        assert ws.receive_json()["type"] == "error"
        # The connection is still alive and functional afterwards.
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        reply = ws.receive_json()
        assert reply["type"] == "tree"
        assert texts(reply["tree"]) == ["Count: 1"]


def test_handler_exception_replies_error_and_server_survives() -> None:
    app = ui.App(title="Boom")

    @app.page("/")
    def boom(page: ui.Page) -> None:
        page.text("ready")

        def explode() -> None:
            raise RuntimeError("kaboom-secret-detail")

        page.button("Explode", on_click=explode)

    client = TestClient(create_app(app), raise_server_exceptions=False)
    payload = create_session(client)
    button_id = element_id(payload["tree"], "button")
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        reply = ws.receive_json()
    assert reply["type"] == "error"
    # No traceback or internal detail leaks to the client.
    assert "kaboom-secret-detail" not in reply["message"]
    assert "Traceback" not in reply["message"]
    # The server still serves brand-new sessions.
    fresh = create_session(client)
    assert texts(fresh["tree"]) == ["ready"]


def test_root_serves_frontend_or_placeholder() -> None:
    client = TestClient(create_app(make_counter_app()))
    response = client.get("/")
    assert response.status_code == 200
    assert "Zolvane" in response.text  # built frontend or the placeholder page


@pytest.mark.parametrize("path", ["/", "/some/other/page"])
def test_spa_fallback_serves_shell(path: str) -> None:
    client = TestClient(create_app(make_counter_app()))
    response = client.get(path)
    assert response.status_code == 200
    assert "Zolvane" in response.text


def test_websocket_cannot_dispatch_after_session_expiry() -> None:
    """Regression test (zombie WebSocket): a connection opened while the
    session was alive must not dispatch events once the session has
    expired — the server re-validates the session on every message,
    answers with an error and closes the connection."""
    store = SessionStore(ttl_seconds=0.5)
    client = TestClient(create_app(make_counter_app(), session_store=store))
    payload = create_session(client)
    button_id = element_id(payload["tree"], "button")
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        # The connection works while the session is alive.
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        assert texts(ws.receive_json()["tree"]) == ["Count: 1"]
        # Clicking refreshed the idle clock; wait well past the TTL.
        # M3b: the expiry watcher may proactively close the socket,
        # or the next message gets the session-expired error and a
        # close — either way the event must not dispatch.
        time.sleep(1.0)
        try:
            ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
            reply = ws.receive_json()
            assert reply["type"] == "error"
            assert "expired" in reply["message"]
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()
        except WebSocketDisconnect:
            pass  # proactively terminated by the expiry watcher
    # The expired session is gone: even the tree endpoint says 404.
    assert client.get(f"/api/sessions/{payload['session_id']}/tree").status_code == 404
