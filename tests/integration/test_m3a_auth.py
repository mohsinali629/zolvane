"""M3a auth hook + session/principal separation — integration tests.

Covers: creation accept/reject/exception/invalid-return, principal
binding enforced on tree/upload/SSE/WebSocket (a valid session id
with missing or wrong-principal credentials is refused), WebSocket
per-message re-check (revocation mid-connection), no-auth
back-compat, per-principal session cap, and ``page.principal``.
"""

from typing import Any

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import zolvane as ui
from zolvane.server import create_app


def header_auth(request: ui.AuthRequest) -> str | None:
    """Test hook: the ``x-user`` header is the principal."""
    return request.header("x-user")


def make_app(**app_kwargs: Any) -> ui.App:
    app = ui.App(title="Auth demo", **app_kwargs)

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.text(f"Principal: {page.principal}")
        page.text(f"Count: {page.state.get('count', 0)}")

        def increment() -> None:
            page.state["count"] = page.state.get("count", 0) + 1

        page.button("Increment", on_click=increment)
        page.file_upload("Upload")

    return app


def create_session(client: TestClient, user: str | None = "alice") -> dict[str, Any]:
    headers = {"x-user": user} if user is not None else {}
    response = client.post("/api/sessions", json={"path": "/"}, headers=headers)
    assert response.status_code == 200
    payload: dict[str, Any] = response.json()
    return payload


def tree_text(payload: dict[str, Any]) -> str:
    texts = [
        node["props"]["text"] for node in payload["tree"]["children"] if node["type"] == "text"
    ]
    return " | ".join(texts)


# -- creation: accept / reject / fail closed -----------------------------------


def test_creation_accept_binds_principal_and_page_sees_it() -> None:
    client = TestClient(create_app(make_app(auth=header_auth)))
    payload = create_session(client, "alice")
    assert "Principal: alice" in tree_text(payload)


def test_creation_reject_is_401_and_creates_nothing() -> None:
    client = TestClient(create_app(make_app(auth=header_auth, max_sessions=1)))
    response = client.post("/api/sessions", json={"path": "/"})
    assert response.status_code == 401
    assert response.json() == {"error": "authentication required"}
    # The refused attempt consumed no slot: alice can still create.
    create_session(client, "alice")


def test_creation_hook_exception_fails_closed_500() -> None:
    def broken(request: ui.AuthRequest) -> str | None:
        raise RuntimeError("secret-token-value must not leak")

    client = TestClient(create_app(make_app(auth=broken)), raise_server_exceptions=False)
    response = client.post("/api/sessions", json={"path": "/"}, headers={"x-user": "alice"})
    assert response.status_code == 500
    assert "secret-token-value" not in response.text


@pytest.mark.parametrize("bad", [True, 42, "", "x" * 2000])
def test_creation_invalid_hook_return_fails_closed(bad: Any) -> None:
    client = TestClient(
        create_app(make_app(auth=lambda request: bad)), raise_server_exceptions=False
    )
    response = client.post("/api/sessions", json={"path": "/"}, headers={"x-user": "alice"})
    assert response.status_code == 500


def test_async_hook_and_cookie_credentials() -> None:
    async def cookie_auth(request: ui.AuthRequest) -> str | None:
        return request.cookie("session_user")

    client = TestClient(create_app(make_app(auth=cookie_auth)))
    assert client.post("/api/sessions", json={"path": "/"}).status_code == 401
    response = client.post(
        "/api/sessions", json={"path": "/"}, headers={"cookie": "session_user=carol"}
    )
    assert response.status_code == 200
    assert "Principal: carol" in tree_text(response.json())


def test_auth_must_be_callable_and_principal_cap_requires_auth() -> None:
    with pytest.raises(TypeError):
        ui.App(title="x", auth="alice")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        ui.App(title="x", max_sessions_per_principal=2)


# -- binding on session-scoped endpoints ----------------------------------------


def test_tree_requires_same_principal() -> None:
    client = TestClient(create_app(make_app(auth=header_auth)))
    session_id = create_session(client, "alice")["session_id"]
    url = f"/api/sessions/{session_id}/tree"
    assert client.get(url, headers={"x-user": "alice"}).status_code == 200
    # Stolen session id alone is not enough; wrong principal neither.
    assert client.get(url).status_code == 403
    assert client.get(url, headers={"x-user": "bob"}).status_code == 403
    # Unauthenticated probing cannot distinguish known/unknown ids.
    assert client.get("/api/sessions/nope/tree").status_code == 403
    assert client.get("/api/sessions/nope/tree", headers={"x-user": "alice"}).status_code == 404


def test_upload_requires_same_principal() -> None:
    client = TestClient(create_app(make_app(auth=header_auth)))
    payload = create_session(client, "alice")
    session_id = payload["session_id"]
    upload_id = next(
        node["id"] for node in payload["tree"]["children"] if node["type"] == "file_upload"
    )
    url = f"/api/sessions/{session_id}/upload?element_id={upload_id}"
    files = {"file": ("a.txt", b"hello", "text/plain")}
    data = {"element_id": upload_id}
    assert client.post(url, files=files, data=data).status_code == 403
    assert client.post(url, files=files, data=data, headers={"x-user": "bob"}).status_code == 403
    assert client.post(url, files=files, data=data, headers={"x-user": "alice"}).status_code == 200


def test_sse_requires_same_principal() -> None:
    client = TestClient(create_app(make_app(auth=header_auth)))
    session_id = create_session(client, "alice")["session_id"]
    url = f"/api/sessions/{session_id}/events"
    assert client.get(url).status_code == 403
    assert client.get(url, headers={"x-user": "bob"}).status_code == 403


def test_websocket_requires_same_principal() -> None:
    client = TestClient(create_app(make_app(auth=header_auth)))
    payload = create_session(client, "alice")
    session_id = payload["session_id"]
    button_id = next(node["id"] for node in payload["tree"]["children"] if node["type"] == "button")
    # No credentials: handshake refused.
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(f"/ws/{session_id}"):
        pass
    # Wrong principal: accepted, then forbidden + close.
    with client.websocket_connect(f"/ws/{session_id}", headers={"x-user": "bob"}) as ws:
        assert ws.receive_json()["message"] == "forbidden"
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    # Right principal: events dispatch normally.
    with client.websocket_connect(f"/ws/{session_id}", headers={"x-user": "alice"}) as ws:
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        reply = ws.receive_json()
        assert reply["type"] == "tree"
        assert "Count: 1" in tree_text(reply)


def test_websocket_revocation_mid_connection() -> None:
    allowed = {"alice"}

    def revocable(request: ui.AuthRequest) -> str | None:
        user = request.header("x-user")
        return user if user in allowed else None

    client = TestClient(create_app(make_app(auth=revocable)))
    payload = create_session(client, "alice")
    button_id = next(node["id"] for node in payload["tree"]["children"] if node["type"] == "button")
    with client.websocket_connect(
        f"/ws/{payload['session_id']}", headers={"x-user": "alice"}
    ) as ws:
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        assert ws.receive_json()["type"] == "tree"
        allowed.discard("alice")  # credentials revoked mid-connection
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        assert ws.receive_json()["message"] == "forbidden"
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def test_scoped_hook_exception_fails_closed() -> None:
    calls = {"n": 0}

    def flaky(request: ui.AuthRequest) -> str | None:
        calls["n"] += 1
        if calls["n"] > 1:
            raise RuntimeError("boom")
        return request.header("x-user")

    client = TestClient(create_app(make_app(auth=flaky)), raise_server_exceptions=False)
    session_id = create_session(client, "alice")["session_id"]
    response = client.get(f"/api/sessions/{session_id}/tree", headers={"x-user": "alice"})
    assert response.status_code == 500
    assert "boom" not in response.text


# -- caps and back-compat --------------------------------------------------------


def test_per_principal_session_cap() -> None:
    client = TestClient(create_app(make_app(auth=header_auth, max_sessions_per_principal=2)))
    create_session(client, "alice")
    create_session(client, "alice")
    response = client.post("/api/sessions", json={"path": "/"}, headers={"x-user": "alice"})
    assert response.status_code == 503
    create_session(client, "bob")  # another principal is unaffected


def test_no_auth_back_compat() -> None:
    client = TestClient(create_app(make_app()))
    payload = create_session(client, None)
    assert "Principal: None" in tree_text(payload)
    session_id = payload["session_id"]
    assert client.get(f"/api/sessions/{session_id}/tree").status_code == 200
    button_id = next(node["id"] for node in payload["tree"]["children"] if node["type"] == "button")
    with client.websocket_connect(f"/ws/{session_id}") as ws:
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        assert "Count: 1" in tree_text(ws.receive_json())
