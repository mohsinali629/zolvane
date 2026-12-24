"""M3b session expiry/rotation hardening — fake-clock tests.

Covers: App lifetime config defaults/validation, idle expiry,
absolute expiry despite activity, activity resetting idle, SSE
keep-alives NOT counting as activity, expiry freeing
state/uploads/streams and cancelling stream tasks, rotation
preserving state + principal binding with a bounded grace alias,
expired sessions not counting against caps, proactive WS/SSE
termination on expiry, and no-config back-compat.

Time is driven by an injected fake clock (``SessionStore(clock=)``)
— no real sleeps except tiny watcher/keep-alive polls monkeypatched
to centiseconds.
"""

import asyncio
import threading
import time
from typing import Any

import httpx2 as httpx
import pytest
import uvicorn
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import zolvane as ui
import zolvane.server as server_module
from zolvane.server import _consume_stream_chunks, create_app
from zolvane.session import SessionStore, UploadedFile


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make_app(**app_kwargs: Any) -> ui.App:
    app = ui.App(title="Expiry demo", **app_kwargs)

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.text(f"Count: {page.state.get('count', 0)}")

        def increment() -> None:
            page.state["count"] = page.state.get("count", 0) + 1

        page.button("Increment", on_click=increment)
        page.file_upload("Upload")

    return app


def make_store(clock: FakeClock, **kwargs: Any) -> SessionStore:
    defaults: dict[str, Any] = {
        "idle_timeout": 100.0,
        "max_lifetime": 1000.0,
        "rotation_interval": 50.0,
        "rotation_grace": 10.0,
        "clock": clock,
    }
    defaults.update(kwargs)
    return SessionStore(**defaults)


def create_session(client: TestClient, headers: dict[str, str] | None = None) -> dict[str, Any]:
    response = client.post("/api/sessions", json={"path": "/"}, headers=headers or {})
    assert response.status_code == 200
    payload: dict[str, Any] = response.json()
    return payload


def button_id(payload: dict[str, Any]) -> str:
    return next(node["id"] for node in payload["tree"]["children"] if node["type"] == "button")


def texts(tree: dict[str, Any]) -> list[str]:
    return [node["props"]["text"] for node in tree["children"] if node["type"] == "text"]


# -- config -------------------------------------------------------------------


def test_app_lifetime_defaults_and_validation() -> None:
    app = ui.App()
    assert app.session_idle_timeout == 1800.0
    assert app.session_max_lifetime == 86400.0
    assert app.session_rotation_interval == 3600.0
    disabled = ui.App(
        session_idle_timeout=None,
        session_max_lifetime=None,
        session_rotation_interval=None,
    )
    assert disabled.session_idle_timeout is None
    assert disabled.session_max_lifetime is None
    assert disabled.session_rotation_interval is None
    for bad in (0, -1, float("inf"), float("nan"), True, "60"):
        with pytest.raises(ValueError):
            ui.App(session_idle_timeout=bad)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            ui.App(session_max_lifetime=bad)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            ui.App(session_rotation_interval=bad)  # type: ignore[arg-type]


def test_no_config_back_compat_id_stable_across_activity() -> None:
    client = TestClient(create_app(make_app()))
    payload = create_session(client)
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_json({"type": "event", "element_id": button_id(payload), "event": "click"})
        reply = ws.receive_json()
        assert texts(reply["tree"]) == ["Count: 1"]
        # Reply carries the current id; with defaults it is unchanged
        # (rotation is due only after an hour).
        assert reply["session_id"] == payload["session_id"]


# -- store-level expiry ---------------------------------------------------------


def test_idle_expiry_and_activity_resets_idle() -> None:
    clock = FakeClock()
    store = make_store(clock)
    session = store.create("/")
    clock.advance(90)
    session.touch()  # activity at t+90
    clock.advance(90)  # 180 since creation, 90 since activity
    assert store.get(session.id) is session
    clock.advance(11)  # 101 since activity > idle 100
    assert store.get(session.id) is None
    assert len(store) == 0
    assert session.closed


def test_absolute_expiry_despite_activity() -> None:
    clock = FakeClock()
    store = make_store(clock, idle_timeout=10_000.0, max_lifetime=100.0)
    session = store.create("/")
    for _ in range(9):
        clock.advance(10)
        session.touch()
        assert store.get(session.id) is session
    clock.advance(11)  # 101 since creation, 11 since activity
    assert store.get(session.id) is None
    assert session.closed


def test_disabled_bounds_never_expire() -> None:
    clock = FakeClock()
    store = make_store(clock, idle_timeout=None, max_lifetime=None, rotation_interval=None)
    session = store.create("/")
    clock.advance(10**9)
    assert store.get(session.id) is session
    assert store.rotate_if_due(session) is False
    assert session.id_issued_at == 1000.0


def test_expired_session_frees_state_uploads_streams_and_cancels_tasks() -> None:
    clock = FakeClock()
    store = make_store(clock)
    session = store.create("/")
    session.state["secret"] = "value"
    session.uploads["el-1"] = UploadedFile("a.txt", 5, "text/plain", b"hello")
    session.streams["out"] = "partial"
    state = session.stream_state("out")
    assert state is not None

    async def scenario() -> None:
        async def never() -> None:
            await asyncio.sleep(3600)

        task = asyncio.ensure_future(never())
        session.stream_tasks.add(task)
        timer = asyncio.ensure_future(never())
        state.timer = timer
        clock.advance(101)
        assert store.get(session.id) is None
        assert session.closed
        assert session.state == {}
        assert session.uploads == {}
        assert session.streams == {}
        assert session.sse_queues == set()
        await asyncio.sleep(0)
        assert task.cancelled() or task.done()
        assert timer.cancelled() or timer.done()

    asyncio.run(scenario())


def test_expired_sessions_and_aliases_do_not_count_against_caps() -> None:
    clock = FakeClock()
    store = make_store(clock)
    first = store.create("/", client_host="10.0.0.1", principal="alice")
    store.create("/", client_host="10.0.0.1", principal="alice")
    clock.advance(60)  # rotation due for both
    assert store.rotate_if_due(first) is True
    assert store.live_count() == 2  # alias is not a third session
    assert store.live_count_for_client("10.0.0.1") == 2
    assert store.live_count_for_principal("alice") == 2
    clock.advance(101)  # both idle-expire (last activity = creation)
    assert store.live_count() == 0
    assert store.live_count_for_principal("alice") == 0
    assert len(store) == 0


def test_idle_expiry_deferred_while_dispatch_lock_held() -> None:
    clock = FakeClock()
    store = make_store(clock)
    session = store.create("/")

    async def scenario() -> None:
        async with session.lock:
            clock.advance(101)  # idle deadline passes mid-dispatch
            assert store.get(session.id) is session  # deferred, not killed
            session.touch()  # dispatch completion activity
        clock.advance(101)
        assert store.get(session.id) is None

    asyncio.run(scenario())


# -- store-level rotation -------------------------------------------------------


def test_rotation_grace_alias_then_old_id_dead() -> None:
    clock = FakeClock()
    store = make_store(clock)
    session = store.create("/", principal="alice")
    session.state["count"] = 7
    old_id = session.id
    assert store.rotate_if_due(session) is False  # not due yet
    clock.advance(50)
    assert store.rotate_if_due(session) is True
    new_id = session.id
    assert new_id != old_id
    assert session.state == {"count": 7}  # state preserved
    assert session.principal == "alice"  # binding preserved
    assert session.created_at == 1000.0  # absolute anchor unmoved
    assert store.get(old_id) is session  # grace alias
    assert store.get(new_id) is session
    clock.advance(11)  # past the 10 s grace window
    assert store.get(old_id) is None  # old id dead
    assert store.get(new_id) is session  # session itself alive
    # A second rotation replaces the alias; the first old id stays dead.
    clock.advance(50)
    session.touch()
    assert store.rotate_if_due(session) is True
    assert store.get(old_id) is None
    assert store.get(new_id) is session


def test_rotation_does_not_extend_absolute_lifetime() -> None:
    clock = FakeClock()
    store = make_store(clock, idle_timeout=10_000.0, max_lifetime=120.0)
    session = store.create("/")
    clock.advance(60)
    assert store.rotate_if_due(session) is True
    session.touch()
    clock.advance(61)  # 121 since creation
    assert store.get(session.id) is None


# -- server-level expiry/rotation ----------------------------------------------


def test_expired_session_answers_like_unknown_session() -> None:
    clock = FakeClock()
    store = make_store(clock)
    client = TestClient(create_app(make_app(), session_store=store))
    payload = create_session(client)
    session_id = payload["session_id"]
    clock.advance(101)
    expired = client.get(f"/api/sessions/{session_id}/tree")
    unknown = client.get("/api/sessions/does-not-exist/tree")
    assert expired.status_code == unknown.status_code == 404
    assert expired.json() == unknown.json() == {"error": "unknown session"}
    upload = client.post(
        f"/api/sessions/{session_id}/upload",
        files={"file": ("a.txt", b"hi", "text/plain")},
        data={"element_id": "el-1"},
    )
    assert upload.status_code == 404


def test_rotation_over_websocket_preserves_state_and_binding() -> None:
    clock = FakeClock()
    store = make_store(clock)

    def auth(request: ui.AuthRequest) -> str | None:
        return request.header("x-user")

    client = TestClient(create_app(make_app(auth=auth), session_store=store))
    payload = create_session(client, headers={"x-user": "alice"})
    old_id = payload["session_id"]
    with client.websocket_connect(f"/ws/{old_id}", headers={"x-user": "alice"}) as ws:
        ws.send_json({"type": "event", "element_id": button_id(payload), "event": "click"})
        reply = ws.receive_json()
        assert reply["session_id"] == old_id  # not due yet
        clock.advance(60)  # rotation due (idle is 100, still live)
        ws.send_json({"type": "event", "element_id": button_id(payload), "event": "click"})
        reply = ws.receive_json()
        new_id = reply["session_id"]
        assert new_id != old_id
        assert texts(reply["tree"]) == ["Count: 2"]  # state preserved
        # The same socket keeps working under the new id.
        ws.send_json({"type": "event", "element_id": button_id(payload), "event": "click"})
        assert texts(ws.receive_json()["tree"]) == ["Count: 3"]
    # Grace alias: old id still resolves and names the current id.
    grace = client.get(f"/api/sessions/{old_id}/tree", headers={"x-user": "alice"})
    assert grace.status_code == 200
    assert grace.json()["session_id"] == new_id
    # Binding intact: bob cannot use the new id (or the alias).
    assert client.get(f"/api/sessions/{new_id}/tree", headers={"x-user": "bob"}).status_code == 403
    assert client.get(f"/api/sessions/{old_id}/tree", headers={"x-user": "bob"}).status_code == 403
    # After grace, the old id is dead; the new id lives.
    clock.advance(11)
    assert (
        client.get(f"/api/sessions/{old_id}/tree", headers={"x-user": "alice"}).status_code == 404
    )
    assert (
        client.get(f"/api/sessions/{new_id}/tree", headers={"x-user": "alice"}).status_code == 200
    )


def test_rotation_on_tree_fetch_and_upload() -> None:
    clock = FakeClock()
    store = make_store(clock)
    client = TestClient(create_app(make_app(), session_store=store))
    payload = create_session(client)
    old_id = payload["session_id"]
    clock.advance(60)
    fetched = client.get(f"/api/sessions/{old_id}/tree")
    assert fetched.status_code == 200
    rotated_id = fetched.json()["session_id"]
    assert rotated_id != old_id
    clock.advance(60)
    upload_id = next(
        node["id"] for node in payload["tree"]["children"] if node["type"] == "file_upload"
    )
    response = client.post(
        f"/api/sessions/{rotated_id}/upload?element_id={upload_id}",
        files={"file": ("a.txt", b"hello", "text/plain")},
        data={"element_id": upload_id},
    )
    assert response.status_code == 200
    assert response.json()["session_id"] != rotated_id


def test_websocket_watcher_terminates_expired_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(server_module, "_EXPIRY_POLL_SECONDS", 0.02)
    clock = FakeClock()
    store = make_store(clock)
    client = TestClient(create_app(make_app(), session_store=store))
    payload = create_session(client)
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        clock.advance(101)  # idle-expire with the socket open, no message sent
        with pytest.raises(WebSocketDisconnect) as excinfo:
            ws.receive_json()
        assert excinfo.value.code == 1008
    assert len(store) == 0


def test_sse_keepalive_is_not_activity_and_expiry_ends_stream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(server_module, "_SSE_KEEPALIVE_SECONDS", 0.05)
    clock = FakeClock()
    store = make_store(clock)
    config = uvicorn.Config(
        create_app(make_app(), session_store=store),
        host="127.0.0.1",
        port=0,
        log_level="error",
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
            session = store.get(payload["session_id"])
            assert session is not None
            last_seen = session.last_seen
            with http.stream("GET", f"/api/sessions/{payload['session_id']}/events") as response:
                assert response.status_code == 200
                lines = response.iter_lines()
                # At least one keep-alive arrives...
                assert next(lines) == ": keep-alive"
                # ...and it did not count as activity.
                assert session.last_seen == last_seen
                # Idle-expire: the next keep-alive tick ends the stream.
                clock.advance(101)
                remaining = list(lines)
                assert all(line in ("", ": keep-alive") for line in remaining)
            assert len(store) == 0
            assert http.get(f"/api/sessions/{payload['session_id']}/tree").status_code == 404
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_stream_progress_counts_as_activity() -> None:
    clock = FakeClock()
    store = make_store(clock)
    session = store.create("/")
    clock.advance(90)
    published: list[tuple[str, dict[str, Any]]] = []

    async def scenario() -> None:
        import threading as _threading

        queue: asyncio.Queue[tuple[str, str | None]] = asyncio.Queue()
        queue.put_nowait(("chunk", "abcd"))
        queue.put_nowait(("done", None))
        failure, finished = await _consume_stream_chunks(
            session=session,
            stream_key="out",
            queue=queue,
            slots=_threading.Semaphore(10),
            publish=lambda _s, event, data: published.append((event, data)),
            max_stream_chars=1000,
        )
        assert failure is None and finished

    asyncio.run(scenario())
    assert session.last_seen == clock.now  # chunk progress touched
    clock.advance(90)  # 180 since creation, 90 since progress
    assert store.get(session.id) is session
