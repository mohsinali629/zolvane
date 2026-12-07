"""Phase 9, Item 1: per-session dispatch serialisation.

The panel's static finding: nothing serialised two dispatches against
one session — a second WebSocket connection sharing the session id
(or a stream completing mid-dispatch) could interleave its
handler/render section with another dispatch's, because an ``await``
inside an async handler is a genuine interleaving window on the
event loop.

These tests were written before the fix:

* ``test_concurrent_dispatches_on_one_session_are_serialised`` and
  ``test_two_websocket_connections_share_the_serialisation`` FAILED
  on the pre-fix code with the handler order
  ``[enter, enter, exit, exit]`` — the two handler bodies overlapped.
* ``test_dispatch_proceeds_while_a_stream_is_running`` passed before
  and after: it pins the other half of the contract — the lock must
  NOT be held for a stream's whole lifetime, or a long stream would
  freeze the session's interactivity.
"""

import asyncio
import threading
import time
from typing import Any

from starlette.testclient import TestClient

import zolvane as ui
from zolvane.server import (
    DispatchError,
    EventMessage,
    create_app,
    dispatch_event,
    dispatch_event_async,
)
from zolvane.session import Session, SessionStore


def make_session(app: ui.App) -> Session:
    session = Session(session_id="test-session", path="/")
    app.render(session)
    return session


def only_element_id(session: Session, element_type: str) -> str:
    (element_id,) = [eid for eid, kind in session.elements.items() if kind == element_type]
    return element_id


def build_slow_handler_app(order: list[str]) -> ui.App:
    app = ui.App(title="Race")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.text("home")

        async def slow() -> None:
            order.append("enter")
            await asyncio.sleep(0.2)
            order.append("exit")

        page.button("Slow", on_click=slow)

    return app


async def test_concurrent_dispatches_on_one_session_are_serialised() -> None:
    order: list[str] = []
    app = build_slow_handler_app(order)
    session = make_session(app)
    button_id = only_element_id(session, "button")
    message = EventMessage(button_id, "click")
    await asyncio.gather(
        dispatch_event_async(app, session, message),
        dispatch_event_async(app, session, message),
    )
    # Serialised: the second handler body starts only after the first
    # has fully finished (including its re-render).
    assert order == ["enter", "exit", "enter", "exit"]


def test_two_websocket_connections_share_the_serialisation() -> None:
    order: list[str] = []
    app = build_slow_handler_app(order)
    store = SessionStore()
    client = TestClient(create_app(app, session_store=store))
    payload = client.post("/api/sessions", json={"path": "/"}).json()
    session = store.get(payload["session_id"])
    assert session is not None
    button_id = only_element_id(session, "button")
    event = {"type": "event", "element_id": button_id, "event": "click"}
    with (
        client.websocket_connect(f"/ws/{session.id}") as ws1,
        client.websocket_connect(f"/ws/{session.id}") as ws2,
    ):
        ws1.send_json(event)
        # Wait until the first dispatch is inside its handler, then
        # fire the second connection's event into that window.
        deadline = time.monotonic() + 5
        while order != ["enter"] and time.monotonic() < deadline:
            time.sleep(0.01)
        assert order == ["enter"]
        ws2.send_json(event)
        assert ws1.receive_json()["type"] == "tree"
        assert ws2.receive_json()["type"] == "tree"
    assert order == ["enter", "exit", "enter", "exit"]


def test_dispatch_proceeds_while_a_stream_is_running() -> None:
    events: list[str] = []
    app = ui.App(title="Streams")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.stream_output("out")

        def generate() -> Any:
            for index in range(20):
                time.sleep(0.1)
                events.append(f"chunk-{index}")
                yield f"chunk {index}\n"
            events.append("stream-end")

        page.button("Start", on_click=generate, stream_into="out")

        def bump() -> None:
            events.append("clicked")
            page.state["n"] = page.state.get("n", 0) + 1

        page.button("Bump", on_click=bump)
        page.text(f"N: {page.state.get('n', 0)}")

    store = SessionStore()
    client = TestClient(create_app(app, session_store=store))
    payload = client.post("/api/sessions", json={"path": "/"}).json()
    session = store.get(payload["session_id"])
    assert session is not None
    buttons = [eid for eid, kind in session.elements.items() if kind == "button"]
    start_id, bump_id = buttons[0], buttons[1]
    with client.websocket_connect(f"/ws/{session.id}") as ws:
        ws.send_json({"type": "event", "element_id": start_id, "event": "click"})
        assert ws.receive_json()["type"] == "tree"  # stream started, reply is immediate
        ws.send_json({"type": "event", "element_id": bump_id, "event": "click"})
        # The click must be handled while the stream is still running
        # (~2 s of chunks): the per-session lock is held around the
        # dispatch and the stream's completion render only, never for
        # the generator's lifetime.
        deadline = time.monotonic() + 1.5
        while "clicked" not in events and time.monotonic() < deadline:
            time.sleep(0.01)
        assert "clicked" in events
        assert "stream-end" not in events  # the stream was still running
        assert ws.receive_json()["type"] == "tree"
        # The stream then completes; its completion render is
        # serialised with dispatches and lands the full buffer.
        deadline = time.monotonic() + 5
        while "stream-end" not in events and time.monotonic() < deadline:
            time.sleep(0.02)
        assert "stream-end" in events
        deadline = time.monotonic() + 5
        tree: dict[str, Any] = {}
        while time.monotonic() < deadline:
            tree = client.get(f"/api/sessions/{session.id}/tree").json()["tree"]
            texts = [str(node.get("props", {})) for node in tree["children"]]
            if any("chunk 19" in text for text in texts):
                break
            time.sleep(0.02)
    assert session.streams["out"].count("chunk") == 20
    assert any("chunk 19" in str(node.get("props", {})) for node in tree["children"])
    assert any("N: 1" in str(node.get("props", {})) for node in tree["children"])


def test_sync_dispatch_still_works_on_a_locked_session() -> None:
    # The frozen sync entry point runs the async dispatch on a fresh
    # loop per call; the session lock must not break that (it is only
    # ever contended on the server's loop).
    calls: list[str] = []
    app = ui.App(title="Sync")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.button("Go", on_click=lambda: calls.append("clicked"))

    session = make_session(app)
    button_id = only_element_id(session, "button")
    message = EventMessage(button_id, "click")
    asyncio.run(dispatch_event_async(app, session, message))
    dispatch_event(app, session, message)
    assert calls == ["clicked", "clicked"]


def test_sync_dispatch_fails_fast_when_lock_held_on_another_loop() -> None:
    # Phase 9 review finding S1: if the session lock is held by an
    # async dispatch running on another thread's event loop, the sync
    # wrapper's fresh loop waits for a wakeup that can never cross
    # loops — the call hung forever, even past the holder's release.
    # The wrapper must fail fast with DispatchError instead.
    calls: list[str] = []
    app = ui.App(title="SyncBusy")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.button("Go", on_click=lambda: calls.append("clicked"))

    session = make_session(app)
    button_id = only_element_id(session, "button")
    message = EventMessage(button_id, "click")

    acquired = threading.Event()
    release = threading.Event()

    def hold_lock() -> None:
        async def hold() -> None:
            async with session.lock:
                acquired.set()
                while not release.is_set():
                    await asyncio.sleep(0.01)

        asyncio.run(hold())

    holder = threading.Thread(target=hold_lock, daemon=True)
    holder.start()
    assert acquired.wait(timeout=5)

    outcome: list[Exception | None] = []

    def call_sync() -> None:
        try:
            dispatch_event(app, session, message)
        except Exception as exc:
            outcome.append(exc)
        else:
            outcome.append(None)

    # The call runs in a thread with a join timeout so a regression
    # fails this test instead of hanging the whole suite.
    caller = threading.Thread(target=call_sync, daemon=True)
    caller.start()
    caller.join(timeout=5)
    assert not caller.is_alive(), "sync dispatch hung on a cross-loop contended lock"
    assert len(outcome) == 1
    assert isinstance(outcome[0], DispatchError)
    assert "another thread or event loop" in str(outcome[0])
    assert calls == []  # the handler never ran

    # Once the holder releases, the uncontended sync path works again.
    release.set()
    holder.join(timeout=5)
    assert not session.lock.locked()
    dispatch_event(app, session, message)
    assert calls == ["clicked"]
