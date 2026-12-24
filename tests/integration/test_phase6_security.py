"""Phase 6 security hardening — integration tests (TestClient).

Covers: the session-creation cap (503, expiry frees capacity), the
security headers on HTTP responses, the WebSocket Origin check, the
per-session upload quota (413), App limit validation, and session
expiry while a modal is open with a live WebSocket.
"""

import time
from typing import Any

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import zolvane as ui
from zolvane.server import CONTENT_SECURITY_POLICY, create_app
from zolvane.session import SessionStore


def make_counter_app(**app_kwargs: Any) -> ui.App:
    app = ui.App(title="Counter", **app_kwargs)

    @app.page("/")
    def counter(page: ui.Page) -> None:
        count = page.state.get("count", 0)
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


# -- App limit validation -------------------------------------------------


def test_app_limits_must_be_positive_ints() -> None:
    with pytest.raises(ValueError):
        ui.App(title="x", max_sessions=0)
    with pytest.raises(ValueError):
        ui.App(title="x", max_sessions=True)
    with pytest.raises(ValueError):
        ui.App(title="x", max_upload_bytes_per_session=-1)
    with pytest.raises(ValueError):
        ui.App(title="x", max_stream_chars=1.5)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        ui.App(title="x", max_concurrent_streams=0)
    app = ui.App(title="x")
    assert app.max_sessions == 1000
    assert app.max_upload_bytes_per_session == 50_000_000
    assert app.max_stream_chars == 1_000_000
    assert app.max_concurrent_streams == 4


# -- Session-creation cap ---------------------------------------------------


def test_session_creation_cap_returns_503() -> None:
    client = TestClient(create_app(make_counter_app(max_sessions=2)))
    create_session(client)
    create_session(client)
    response = client.post("/api/sessions", json={"path": "/"})
    assert response.status_code == 503
    assert "session limit" in response.json()["error"]


def test_expired_sessions_free_capacity() -> None:
    store = SessionStore(ttl_seconds=0.3)
    client = TestClient(create_app(make_counter_app(max_sessions=2), session_store=store))
    create_session(client)
    create_session(client)
    assert client.post("/api/sessions", json={"path": "/"}).status_code == 503
    time.sleep(0.4)  # both sessions idle-expire
    create_session(client)  # capacity was freed by reaping


def test_store_live_count_reaps_expired() -> None:
    store = SessionStore(ttl_seconds=0.2)
    store.create("/")
    store.create("/")
    assert store.live_count() == 2
    time.sleep(0.3)
    assert store.live_count() == 0


# -- Security headers ---------------------------------------------------------


def assert_security_headers(response: Any) -> None:
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["content-security-policy"] == CONTENT_SECURITY_POLICY


def test_security_headers_on_all_http_responses() -> None:
    client = TestClient(create_app(make_counter_app()))
    assert_security_headers(client.get("/"))
    assert_security_headers(client.get("/health"))
    created = client.post("/api/sessions", json={"path": "/"})
    assert_security_headers(created)
    session_id = created.json()["session_id"]
    assert_security_headers(client.get(f"/api/sessions/{session_id}/tree"))
    # Error responses carry the headers too.
    assert_security_headers(client.get("/api/sessions/nope/tree"))


def test_api_responses_carry_cache_control_no_store() -> None:
    """Phase 8: API responses embed per-session state and must not be
    stored by browsers or intermediaries; non-API responses (the app
    shell, health) are not forced to no-store, so static assets stay
    cacheable."""
    client = TestClient(create_app(make_counter_app()))
    created = client.post("/api/sessions", json={"path": "/"})
    assert created.headers["cache-control"] == "no-store"
    session_id = created.json()["session_id"]
    tree = client.get(f"/api/sessions/{session_id}/tree")
    assert tree.headers["cache-control"] == "no-store"
    # API error responses carry it too.
    missing = client.get("/api/sessions/nope/tree")
    assert missing.headers["cache-control"] == "no-store"
    # Outside /api/, no-store is not imposed.
    assert "cache-control" not in client.get("/").headers
    assert "cache-control" not in client.get("/health").headers


def test_csp_allows_only_what_the_frontend_needs() -> None:
    policy = CONTENT_SECURITY_POLICY
    assert "default-src 'self'" in policy
    assert "script-src 'self'" in policy
    # No unsafe-inline for scripts, no wildcard sources, no CDN hosts.
    script_directive = policy.split("script-src")[1].split(";")[0]
    assert "'unsafe-inline'" not in script_directive
    assert "'unsafe-eval'" not in policy
    assert " *" not in policy.replace("img-src 'self' data:", "")
    assert "http:" not in policy and "https:" not in policy


# -- WebSocket Origin check ---------------------------------------------------


def test_websocket_rejects_mismatched_origin() -> None:
    client = TestClient(create_app(make_counter_app()))
    payload = create_session(client)
    with (
        pytest.raises(WebSocketDisconnect) as excinfo,
        client.websocket_connect(
            f"/ws/{payload['session_id']}",
            headers={"origin": "http://evil.example"},
        ),
    ):
        pass
    assert excinfo.value.code == 1008


def test_websocket_rejects_malformed_origin() -> None:
    # An Origin that urlsplit cannot parse (here an unterminated IPv6
    # literal) is treated as a mismatch: a clean 1008 close, never a
    # ValueError escaping the handshake (Phase 6 review fix).
    client = TestClient(create_app(make_counter_app()))
    payload = create_session(client)
    with (
        pytest.raises(WebSocketDisconnect) as excinfo,
        client.websocket_connect(
            f"/ws/{payload['session_id']}",
            headers={"origin": "http://[::1"},
        ),
    ):
        pass
    assert excinfo.value.code == 1008


def test_websocket_allows_matching_origin() -> None:
    client = TestClient(create_app(make_counter_app()))
    payload = create_session(client)
    button_id = next(node["id"] for node in payload["tree"]["children"] if node["type"] == "button")
    with client.websocket_connect(
        f"/ws/{payload['session_id']}", headers={"origin": "http://testserver"}
    ) as ws:
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        reply = ws.receive_json()
    assert reply["type"] == "tree"


def test_websocket_allows_missing_origin() -> None:
    # Non-browser clients (CLIs, tests, native apps) send no Origin.
    client = TestClient(create_app(make_counter_app()))
    payload = create_session(client)
    button_id = next(node["id"] for node in payload["tree"]["children"] if node["type"] == "button")
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        reply = ws.receive_json()
    assert reply["type"] == "tree"


# -- Per-session upload quota ---------------------------------------------------


def make_upload_app(captured: dict[str, Any], **app_kwargs: Any) -> ui.App:
    app = ui.App(title="Uploads", **app_kwargs)

    @app.page("/")
    def main(page: ui.Page) -> None:
        captured["first"] = page.file_upload("First")
        captured["second"] = page.file_upload("Second")

    return app


def upload(client: TestClient, session_id: str, element_id: str, data: bytes) -> Any:
    return client.post(
        f"/api/sessions/{session_id}/upload",
        files={"file": ("f.bin", data, "application/octet-stream")},
        data={"element_id": element_id},
    )


def test_upload_quota_caps_total_bytes_per_session() -> None:
    captured: dict[str, Any] = {}
    app = make_upload_app(captured, max_upload_bytes_per_session=30)
    client = TestClient(create_app(app))
    payload = create_session(client)
    session_id = payload["session_id"]
    uploads = {
        node["props"]["label"]: node["id"]
        for node in payload["tree"]["children"]
        if node["type"] == "file_upload"
    }
    # 20 bytes on the first element: fine (20 <= 30).
    assert upload(client, session_id, uploads["First"], b"x" * 20).status_code == 200
    # Another 20 on the second element would make 40 > 30: refused.
    response = upload(client, session_id, uploads["Second"], b"y" * 20)
    assert response.status_code == 413
    assert "quota" in response.json()["error"]
    # Replacing the first element's file frees its old bytes first:
    # 25 bytes replacing 20 leaves the total at 25 <= 30.
    assert upload(client, session_id, uploads["First"], b"z" * 25).status_code == 200
    assert captured["first"].size == 25
    # Even 10 more bytes on the second element now cross the quota.
    assert upload(client, session_id, uploads["Second"], b"y" * 10).status_code == 413
    # ...while a 5-byte file exactly reaches it.
    assert upload(client, session_id, uploads["Second"], b"y" * 5).status_code == 200


# -- Session expiry with an open modal and a live WebSocket ---------------------


def test_session_expiring_with_open_modal_rejects_further_events() -> None:
    app = ui.App(title="Modal")

    @app.page("/")
    def main(page: ui.Page) -> None:
        page.button("Open", on_click=lambda: page.open_modal("m"))
        with page.modal("m", "Dialog"):
            page.text("inside")

    store = SessionStore(ttl_seconds=0.5)
    client = TestClient(create_app(app, session_store=store))
    payload = create_session(client)
    session_id = payload["session_id"]
    open_id = payload["tree"]["children"][0]["id"]
    with client.websocket_connect(f"/ws/{session_id}") as ws:
        ws.send_json({"type": "event", "element_id": open_id, "event": "click"})
        reply = ws.receive_json()
        modal = next(node for node in reply["tree"]["children"] if node["type"] == "modal")
        time.sleep(0.7)  # the session idle-expires while the modal is open
        # M3b: proactive watcher close, or session-expired error +
        # close on the next message; never a dispatch.
        try:
            ws.send_json({"type": "event", "element_id": modal["id"], "event": "close"})
            reply = ws.receive_json()
            assert reply == {"type": "error", "message": "session expired"}
            with pytest.raises(WebSocketDisconnect) as excinfo:
                ws.receive_json()
            assert excinfo.value.code == 1008
        except WebSocketDisconnect as excinfo:
            assert excinfo.code == 1008
