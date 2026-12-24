"""Phase 9 hardening — integration tests (Items 2, 3, 4).

Item 2: the upload endpoint must abort an oversize body *while it is
arriving* when the request carries no Content-Length (chunked), not
only after the whole body has been consumed. Item 3: SSE/stream
queues are bounded with a drop-the-slow-subscriber policy, and
WebSocket messages have a size cap. Item 4: session creation is
limited per client, and the HTTP session-creation/upload endpoints
apply the same Origin policy as the WebSocket handshake.

Each test here was written against the pre-fix code first; the
docstrings record what the pre-fix behaviour was.
"""

import asyncio
import time
from typing import Any

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import zolvane as ui
from zolvane.server import _MAX_QUEUED_SSE_EVENTS, create_app
from zolvane.session import SessionStore


def make_upload_app(captured: dict[str, Any], max_bytes: int = 1000) -> ui.App:
    app = ui.App(title="Upload")

    @app.page("/")
    def home(page: ui.Page) -> None:
        captured["uploaded"] = page.file_upload("Pick a file", max_bytes=max_bytes)

    return app


def upload_element_id(session: Any) -> str:
    (element_id,) = [
        eid for eid, spec in session.input_specs.items() if spec.get("kind") == "file_upload"
    ]
    return element_id


# -- Item 2: streaming upload early abort --------------------------------------


class DripFeed:
    """An ASGI receive channel the test feeds chunk by chunk.

    ``pulled`` counts the body bytes the server has actually consumed
    — the observable difference between "reject after reading
    everything" and "abort early".
    """

    def __init__(self) -> None:
        self._queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.pulled = 0

    async def receive(self) -> dict[str, Any]:
        message = await self._queue.get()
        if message["type"] == "http.request":
            self.pulled += len(message.get("body", b""))
        return message

    def feed(self, body: bytes, *, more_body: bool = True) -> None:
        self._queue.put_nowait({"type": "http.request", "body": body, "more_body": more_body})


def multipart_body(element_id: str, file_bytes: bytes, boundary: str = "zvtest") -> bytes:
    preamble = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="element_id"\r\n\r\n{element_id}\r\n'
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="big.bin"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode()
    epilogue = f"\r\n--{boundary}--\r\n".encode()
    return preamble + file_bytes + epilogue


async def test_chunked_upload_is_aborted_before_the_body_is_consumed() -> None:
    """Pre-fix: with no Content-Length, the endpoint parsed the whole
    body and only then applied the exact size check — this test fed
    all 60 chunks before any response arrived. Post-fix the 413 must
    arrive while the body is still in flight, and the server must not
    have consumed more than the cap plus the chunk that crossed it.
    """
    captured: dict[str, Any] = {}
    app = make_upload_app(captured, max_bytes=1000)
    store = SessionStore()
    asgi_app = create_app(app, session_store=store)
    session = store.create("/")
    app.render(session)
    element_id = upload_element_id(session)

    body = multipart_body(element_id, b"x" * 120_000)
    chunk_size = 2000
    chunks = [body[i : i + chunk_size] for i in range(0, len(body), chunk_size)]
    scope: dict[str, Any] = {
        "type": "http",
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": f"/api/sessions/{session.id}/upload",
        "raw_path": f"/api/sessions/{session.id}/upload".encode(),
        "query_string": f"element_id={element_id}".encode(),
        "headers": [
            (b"host", b"testserver"),
            (b"content-type", b"multipart/form-data; boundary=zvtest"),
        ],
        "client": ("203.0.113.7", 5000),
        "server": ("testserver", 80),
    }
    feed = DripFeed()
    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    task = asyncio.ensure_future(asgi_app(scope, feed.receive, send))
    fed = 0
    try:
        for index, chunk in enumerate(chunks):
            feed.feed(chunk, more_body=True)
            fed = index + 1
            await asyncio.sleep(0.01)
            if any(message["type"] == "http.response.start" for message in sent):
                break
        else:
            # No early response: deliver the end of the body so the
            # (pre-fix) endpoint can finish parsing and answer.
            feed.feed(b"", more_body=False)
        await asyncio.wait_for(task, timeout=10)
    finally:
        if not task.done():
            task.cancel()
    start = next(message for message in sent if message["type"] == "http.response.start")
    assert start["status"] == 413
    # The response arrived before the whole body was fed...
    assert fed < len(chunks)
    # ...and the server never consumed past the cap (the element's
    # 1000-byte limit + the 64 KiB multipart overhead allowance) by
    # more than the one chunk that crossed it.
    assert feed.pulled <= 1000 + 64 * 1024 + chunk_size
    assert captured["uploaded"] is None


def test_chunked_upload_within_limits_still_works() -> None:
    """A chunked (no Content-Length) upload under the limit must keep
    working end to end — the early-abort cap is not a behaviour change
    for legitimate uploads."""
    captured: dict[str, Any] = {}
    client = TestClient(create_app(make_upload_app(captured, max_bytes=1000)))
    payload = client.post("/api/sessions", json={"path": "/"}).json()
    session_id = payload["session_id"]
    tree = payload["tree"]
    element_id = next(node["id"] for node in tree["children"] if node["type"] == "file_upload")
    body = multipart_body(element_id, b"hello world")

    def drip() -> Any:
        for i in range(0, len(body), 37):  # irregular small chunks
            yield body[i : i + 37]

    response = client.post(
        f"/api/sessions/{session_id}/upload?element_id={element_id}",
        content=drip(),
        headers={"content-type": "multipart/form-data; boundary=zvtest"},
    )
    assert response.status_code == 200
    assert captured["uploaded"] is not None
    assert captured["uploaded"].read() == b"hello world"


def test_chunked_oversize_upload_is_413() -> None:
    """Chunked oversize uploads were already refused (by the post-read
    exact check); they must stay refused."""
    captured: dict[str, Any] = {}
    client = TestClient(create_app(make_upload_app(captured, max_bytes=100)))
    payload = client.post("/api/sessions", json={"path": "/"}).json()
    session_id = payload["session_id"]
    tree = payload["tree"]
    element_id = next(node["id"] for node in tree["children"] if node["type"] == "file_upload")
    body = multipart_body(element_id, b"x" * 5000)

    def drip() -> Any:
        for i in range(0, len(body), 512):
            yield body[i : i + 512]

    response = client.post(
        f"/api/sessions/{session_id}/upload?element_id={element_id}",
        content=drip(),
        headers={"content-type": "multipart/form-data; boundary=zvtest"},
    )
    assert response.status_code == 413
    assert captured["uploaded"] is None


# -- Item 3: bounded queues + WebSocket message cap ------------------------------


def wait_until(predicate: Any, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


def make_stream_app(chunk_count: int) -> ui.App:
    app = ui.App(title="Streamer")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.stream_output("out")

        def generate() -> Any:
            for index in range(chunk_count):
                yield f"{index:05d};"

        page.button("Start", on_click=generate, stream_into="out")

    return app


def start_stream_and_wait(client: TestClient, session: Any) -> None:
    """Click the stream button and wait for the stream task to end.

    The WebSocket is held open while waiting: TestClient's portal
    loop winds down when its last connection closes, which cancels
    in-flight stream tasks — a harness artifact, not server behaviour
    (a real uvicorn loop keeps running, and a browser keeps its
    socket open while a stream runs anyway).
    """
    button_id = next(eid for eid, kind in session.elements.items() if kind == "button")
    with client.websocket_connect(f"/ws/{session.id}") as ws:
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        assert ws.receive_json()["type"] == "tree"
        assert wait_until(lambda: session.active_streams == 0, timeout=20)


def test_sse_subscriber_queue_is_bounded_and_slow_subscriber_dropped() -> None:
    """A subscriber that never reads must not buffer events without
    bound. Pre-fix the queue was unbounded: after a 3,000-chunk stream
    it held all 3,001 published events and was still subscribed.
    Post-fix the publisher drops the subscriber when its queue fills:
    the queue never exceeds the bound and is removed from the
    session's subscriber set (its stream then closes).

    M2b batching note: 3,000 small chunks now publish ~18 coalesced
    frames, not 3,000, so the stand-in queue is sized below the
    frame count to exercise the same drop policy (the endpoint
    creates real subscriber queues with ``_MAX_QUEUED_SSE_EVENTS``;
    the publisher's drop logic is bound-agnostic)."""
    assert _MAX_QUEUED_SSE_EVENTS == 1000
    store = SessionStore()
    client = TestClient(create_app(make_stream_app(3000), session_store=store))
    payload = client.post("/api/sessions", json={"path": "/"}).json()
    session = store.get(payload["session_id"])
    assert session is not None
    # A stand-in subscriber queue whose owner never reads from it.
    never_read: asyncio.Queue[Any] = asyncio.Queue(maxsize=10)
    session.sse_queues.add(never_read)
    start_stream_and_wait(client, session)
    assert wait_until(lambda: len(session.streams.get("out", "")) >= 3000 * 6)
    assert never_read.qsize() <= 10
    assert never_read not in session.sse_queues


def test_stream_of_many_chunks_arrives_complete_and_in_order() -> None:
    """The internal producer→consumer queue bound (backpressure) must
    not lose or reorder chunks: a 5,000-chunk stream lands in the
    session buffer exactly, in order. (Contract test — passes before
    and after; it guards the Item 3 redesign of the handoff.)"""
    store = SessionStore()
    client = TestClient(create_app(make_stream_app(5000), session_store=store))
    payload = client.post("/api/sessions", json={"path": "/"}).json()
    session = store.get(payload["session_id"])
    assert session is not None
    start_stream_and_wait(client, session)
    expected = "".join(f"{index:05d};" for index in range(5000))
    assert wait_until(lambda: session.streams.get("out") == expected, timeout=20)


def make_text_input_app() -> ui.App:
    app = ui.App(title="Echo")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.text_input("Notes")

    return app


def test_oversize_websocket_message_is_rejected_and_closed_1009() -> None:
    """Pre-fix an arbitrarily large message was received, parsed and
    processed (a >1 MiB change value was stored). Post-fix the server
    answers with the usual error shape and closes with 1009 (message
    too big) without storing anything."""
    store = SessionStore()
    client = TestClient(create_app(make_text_input_app(), session_store=store))
    payload = client.post("/api/sessions", json={"path": "/"}).json()
    session = store.get(payload["session_id"])
    assert session is not None
    input_id = next(eid for eid, kind in session.elements.items() if kind == "text_input")
    big_value = "x" * (1_048_576 + 1)
    with client.websocket_connect(f"/ws/{session.id}") as ws:
        ws.send_json(
            {"type": "event", "element_id": input_id, "event": "change", "value": big_value}
        )
        reply = ws.receive_json()
        assert reply["type"] == "error"
        assert "size" in reply["message"]
        with pytest.raises(WebSocketDisconnect) as excinfo:
            ws.receive_json()
        assert excinfo.value.code == 1009
    assert session.inputs.get(input_id) != big_value
    assert input_id not in session.inputs


def test_large_but_legal_websocket_message_still_works() -> None:
    """A big-but-under-the-cap change value (100 KB of text) is a
    legitimate textarea-scale payload and must keep working."""
    store = SessionStore()
    client = TestClient(create_app(make_text_input_app(), session_store=store))
    payload = client.post("/api/sessions", json={"path": "/"}).json()
    session = store.get(payload["session_id"])
    assert session is not None
    input_id = next(eid for eid, kind in session.elements.items() if kind == "text_input")
    value = "y" * 100_000
    with client.websocket_connect(f"/ws/{session.id}") as ws:
        ws.send_json({"type": "event", "element_id": input_id, "event": "change", "value": value})
        assert ws.receive_json()["type"] == "tree"
    assert session.inputs[input_id] == value


# -- Item 4: per-client session limits + HTTP Origin checks ---------------------


def make_counter_app(**app_kwargs: Any) -> ui.App:
    app = ui.App(title="Counter", **app_kwargs)

    @app.page("/")
    def counter(page: ui.Page) -> None:
        page.text("Count: 0")

    return app


def test_per_client_session_limit_returns_503() -> None:
    """Pre-fix the only cap was the global one: one client could hold
    every session slot. Post-fix a client at its per-client limit
    gets 503 while other clients are unaffected."""
    asgi = create_app(make_counter_app(max_sessions_per_client=2))
    client_a = TestClient(asgi, client=("203.0.113.1", 5000))
    client_b = TestClient(asgi, client=("203.0.113.2", 5000))
    assert client_a.post("/api/sessions", json={"path": "/"}).status_code == 200
    assert client_a.post("/api/sessions", json={"path": "/"}).status_code == 200
    response = client_a.post("/api/sessions", json={"path": "/"})
    assert response.status_code == 503
    assert "per-client" in response.json()["error"]
    # A different client still has its full allowance.
    assert client_b.post("/api/sessions", json={"path": "/"}).status_code == 200


def test_per_client_limit_frees_capacity_on_expiry() -> None:
    store = SessionStore(ttl_seconds=0.3)
    client = TestClient(
        create_app(make_counter_app(max_sessions_per_client=1), session_store=store)
    )
    assert client.post("/api/sessions", json={"path": "/"}).status_code == 200
    assert client.post("/api/sessions", json={"path": "/"}).status_code == 503
    time.sleep(0.4)  # the one session idle-expires
    assert client.post("/api/sessions", json={"path": "/"}).status_code == 200


def test_per_client_limit_default_and_validation() -> None:
    assert ui.App(title="x").max_sessions_per_client == 100
    with pytest.raises(ValueError):
        ui.App(title="x", max_sessions_per_client=0)


def test_create_session_rejects_mismatched_origin() -> None:
    """Pre-fix a cross-origin POST created a session (only the
    WebSocket handshake checked Origin)."""
    client = TestClient(create_app(make_counter_app()))
    response = client.post(
        "/api/sessions", json={"path": "/"}, headers={"origin": "http://evil.example"}
    )
    assert response.status_code == 403


def test_create_session_allows_matching_origin() -> None:
    client = TestClient(create_app(make_counter_app()))
    response = client.post(
        "/api/sessions", json={"path": "/"}, headers={"origin": "http://testserver"}
    )
    assert response.status_code == 200


def test_create_session_allows_missing_origin() -> None:
    # Non-browser clients (curl, server-to-server) send no Origin;
    # the WebSocket policy allows them and HTTP mirrors it.
    client = TestClient(create_app(make_counter_app()))
    assert client.post("/api/sessions", json={"path": "/"}).status_code == 200


def test_create_session_rejects_malformed_origin_cleanly() -> None:
    client = TestClient(create_app(make_counter_app()))
    response = client.post("/api/sessions", json={"path": "/"}, headers={"origin": "http://[::1"})
    assert response.status_code == 403  # a clean refusal, never a 500


def test_upload_rejects_mismatched_origin() -> None:
    captured: dict[str, Any] = {}
    client = TestClient(create_app(make_upload_app(captured, max_bytes=1000)))
    payload = client.post("/api/sessions", json={"path": "/"}).json()
    session_id = payload["session_id"]
    element_id = next(
        node["id"] for node in payload["tree"]["children"] if node["type"] == "file_upload"
    )
    files = {"file": ("hello.txt", b"hello world", "text/plain")}
    data = {"element_id": element_id}
    response = client.post(
        f"/api/sessions/{session_id}/upload",
        files=files,
        data=data,
        headers={"origin": "http://evil.example"},
    )
    assert response.status_code == 403
    assert captured["uploaded"] is None
    # Matching Origin: the same upload succeeds.
    response = client.post(
        f"/api/sessions/{session_id}/upload",
        files={"file": ("hello.txt", b"hello world", "text/plain")},
        data=data,
        headers={"origin": "http://testserver"},
    )
    assert response.status_code == 200
    assert captured["uploaded"] is not None
    assert captured["uploaded"].read() == b"hello world"
