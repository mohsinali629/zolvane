"""M2b step 1: server-side stream chunk batching.

Before M2b every yielded chunk published its own SSE ``stream``
frame carrying the full accumulated ``text`` (1,000 4-byte chunks =
2,068,000 B of frames, M0-lite fixture). Chunks are now coalesced:
one frame per 50 ms window or 1,024 pending characters, whichever
first, with terminal items (done / error / buffer cap / cancel)
flushing pending text immediately. The wire format is unchanged —
``chunk`` is the coalesced delta since the previous frame, ``text``
the accumulated buffer.

The batcher rules are tested with a fake clock (no real sleeps);
the consumer coroutine is driven directly with a pre-filled queue;
one integration test drives the real app through TestClient with a
stand-in subscriber queue (the Phase 9 harness pattern).
"""

import asyncio
import threading
import time
from typing import Any

import pytest
from starlette.testclient import TestClient

import zolvane as ui
from zolvane.server import (
    _STREAM_BATCH_MAX_CHARS,
    _STREAM_BATCH_WINDOW_SECONDS,
    _consume_stream_chunks,
    _StreamBatcher,
    create_app,
)
from zolvane.session import Session, SessionStore

# -- batcher rules (fake clock) ------------------------------------------------


def test_batcher_coalesces_within_fixed_window() -> None:
    batcher = _StreamBatcher(window_seconds=0.05, max_chars=1024)
    assert not batcher.pending
    assert batcher.timeout(100.0) is None
    assert batcher.take() is None

    assert batcher.add("ab", now=100.0) is False
    assert batcher.add("cd", now=100.04) is False
    # The window is fixed from the first pending chunk: the second
    # chunk does not extend it.
    assert batcher.timeout(100.04) == pytest.approx(0.01)
    assert batcher.timeout(100.05) == 0.0
    assert batcher.take() == "abcd"
    assert not batcher.pending
    assert batcher.take() is None


def test_batcher_flushes_at_size_threshold() -> None:
    batcher = _StreamBatcher(window_seconds=60.0, max_chars=10)
    assert batcher.add("123456", now=0.0) is False
    assert batcher.add("7890", now=0.0) is True  # exactly at the bound
    assert batcher.take() == "1234567890"
    # A single chunk larger than the bound flushes on its own.
    assert batcher.add("x" * 25, now=1.0) is True
    assert batcher.take() == "x" * 25


def test_batcher_slow_chunks_each_get_their_own_window() -> None:
    batcher = _StreamBatcher(window_seconds=0.05, max_chars=1024)
    for index in range(3):
        start = index * 1.0  # chunks spaced far beyond the window
        assert batcher.add(f"chunk{index}", now=start) is False
        assert batcher.timeout(start + 0.05) == 0.0
        assert batcher.take() == f"chunk{index}"


def test_batcher_empty_chunks_are_pending() -> None:
    batcher = _StreamBatcher(window_seconds=0.05, max_chars=1024)
    assert batcher.add("", now=0.0) is False
    assert batcher.pending
    assert batcher.take() == ""


def test_batching_constants_are_the_documented_bounds() -> None:
    assert _STREAM_BATCH_WINDOW_SECONDS == 0.05
    assert _STREAM_BATCH_MAX_CHARS == 1024


# -- consumer coroutine ---------------------------------------------------------


def run_consumer(
    items: list[tuple[str, str | None]],
    *,
    max_stream_chars: int = 1_000_000,
    window_seconds: float = 60.0,
    max_batch_chars: int = 1024,
) -> tuple[tuple[str | None, bool], list[tuple[str, dict[str, Any]]], Session]:
    """Drive _consume_stream_chunks with a pre-filled producer queue.

    The default window is huge, so any frame published in these
    tests flushed for a reason other than the window (threshold or
    a terminal item) — terminal flush immediacy is proven by the
    consumer returning at all instead of waiting out the window.
    """
    published: list[tuple[str, dict[str, Any]]] = []

    async def scenario() -> tuple[tuple[str | None, bool], Session]:
        session = Session("test-session", "/")
        queue: asyncio.Queue[tuple[str, str | None]] = asyncio.Queue()
        for item in items:
            queue.put_nowait(item)
        result = await _consume_stream_chunks(
            session=session,
            stream_key="out",
            queue=queue,
            slots=threading.Semaphore(1000),
            publish=lambda _session, event, data: published.append((event, data)),
            max_stream_chars=max_stream_chars,
            window_seconds=window_seconds,
            max_batch_chars=max_batch_chars,
        )
        return result, session

    result, session = asyncio.run(scenario())
    return result, published, session


def test_consumer_coalesces_many_chunks_into_one_frame() -> None:
    items: list[tuple[str, str | None]] = [("chunk", "abcd")] * 200
    items.append(("done", None))
    (failure, producer_finished), published, session = run_consumer(items)
    assert failure is None
    assert producer_finished is True
    assert published == [("stream", {"key": "out", "chunk": "abcd" * 200, "text": "abcd" * 200})]
    assert session.streams["out"] == "abcd" * 200


def test_consumer_flushes_on_threshold() -> None:
    items: list[tuple[str, str | None]] = [
        ("chunk", "123456"),
        ("chunk", "7890ab"),  # 12 pending chars >= 10: flush
        ("chunk", "cd"),
        ("done", None),
    ]
    (failure, _), published, _session = run_consumer(items, max_batch_chars=10)
    assert failure is None
    assert [data["chunk"] for _event, data in published] == ["1234567890ab", "cd"]
    assert [data["text"] for _event, data in published] == ["1234567890ab", "1234567890abcd"]


def test_consumer_error_flushes_pending_before_failing() -> None:
    items: list[tuple[str, str | None]] = [
        ("chunk", "partial "),
        ("chunk", "text "),
        ("error", None),
    ]
    (failure, producer_finished), published, session = run_consumer(items)
    assert producer_finished is True
    assert failure is not None and "failed" in failure
    assert published == [
        ("stream", {"key": "out", "chunk": "partial text ", "text": "partial text "})
    ]
    assert session.streams["out"] == "partial text "


def test_consumer_buffer_cap_flushes_truncated_text() -> None:
    items: list[tuple[str, str | None]] = [
        ("chunk", "aaaa "),
        ("chunk", "bbbb "),
        ("chunk", "cccc "),  # crosses the 10-char cap, truncated away
        ("chunk", "dddd "),
        ("done", None),
    ]
    (failure, producer_finished), published, session = run_consumer(items, max_stream_chars=10)
    assert producer_finished is False  # cut short; producer may still run
    assert failure is not None and "maximum length" in failure
    assert published == [("stream", {"key": "out", "chunk": "aaaa bbbb ", "text": "aaaa bbbb "})]
    assert session.streams["out"] == "aaaa bbbb "


def test_consumer_done_with_no_chunks_publishes_nothing() -> None:
    (failure, producer_finished), published, _session = run_consumer([("done", None)])
    assert failure is None
    assert producer_finished is True
    assert published == []


def test_consumer_window_flush_and_slow_stream() -> None:
    """Chunks spaced beyond the window publish one frame each; the
    first frame appears without waiting for the next chunk (added
    latency is at most the window, never the chunk interval)."""
    published: list[tuple[str, dict[str, Any]]] = []

    async def scenario() -> None:
        session = Session("test-session", "/")
        queue: asyncio.Queue[tuple[str, str | None]] = asyncio.Queue()
        task = asyncio.ensure_future(
            _consume_stream_chunks(
                session=session,
                stream_key="out",
                queue=queue,
                slots=threading.Semaphore(1000),
                publish=lambda _s, event, data: published.append((event, data)),
                max_stream_chars=1_000_000,
                window_seconds=0.02,
            )
        )
        queue.put_nowait(("chunk", "one "))
        # Wait well beyond the window but send nothing more: the
        # frame must already be out.
        await asyncio.sleep(0.1)
        assert [data["chunk"] for _e, data in published] == ["one "]
        queue.put_nowait(("chunk", "two "))
        queue.put_nowait(("done", None))
        failure, producer_finished = await asyncio.wait_for(task, timeout=5)
        assert failure is None
        assert producer_finished is True

    asyncio.run(scenario())
    assert [data["chunk"] for _e, data in published] == ["one ", "two "]
    assert published[-1][1]["text"] == "one two "


def test_consumer_cancellation_flushes_pending() -> None:
    published: list[tuple[str, dict[str, Any]]] = []

    async def scenario() -> None:
        session = Session("test-session", "/")
        queue: asyncio.Queue[tuple[str, str | None]] = asyncio.Queue()
        queue.put_nowait(("chunk", "pending "))
        task = asyncio.ensure_future(
            _consume_stream_chunks(
                session=session,
                stream_key="out",
                queue=queue,
                slots=threading.Semaphore(1000),
                publish=lambda _s, event, data: published.append((event, data)),
                max_stream_chars=1_000_000,
                window_seconds=60.0,  # would not flush on its own
            )
        )
        await asyncio.sleep(0.05)  # let the consumer take the chunk
        assert published == []  # still batched, not yet published
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert session.streams["out"] == "pending "

    asyncio.run(scenario())
    assert published == [("stream", {"key": "out", "chunk": "pending ", "text": "pending "})]


# -- integration through the real app -------------------------------------------


def make_app(chunks: list[str], *, fail: bool = False) -> ui.App:
    app = ui.App(title="Batching")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.stream_output("out")

        def generate() -> Any:
            yield from chunks
            if fail:
                raise RuntimeError("boom-marker")

        page.button("Start", on_click=generate, stream_into="out")

    return app


def drive_stream(app: ui.App) -> tuple[list[tuple[str, dict[str, Any]]], Session]:
    store = SessionStore()
    client = TestClient(create_app(app, session_store=store))
    payload = client.post("/api/sessions", json={"path": "/"}).json()
    session = store.get(payload["session_id"])
    assert session is not None
    subscriber: asyncio.Queue[tuple[str, dict[str, Any]]] = asyncio.Queue(maxsize=1000)
    session.sse_queues.add(subscriber)
    button_id = next(eid for eid, kind in session.elements.items() if kind == "button")
    with client.websocket_connect(f"/ws/{session.id}") as ws:
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        assert ws.receive_json()["type"] == "tree"
        deadline = time.monotonic() + 20
        while session.active_streams != 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert session.active_streams == 0
    events = []
    while not subscriber.empty():
        events.append(subscriber.get_nowait())
    return events, session


def test_rapid_stream_publishes_few_frames_complete_and_in_order() -> None:
    events, session = drive_stream(make_app(["abcd"] * 200))
    stream_events = [data for name, data in events if name == "stream"]
    # 200 chunks coalesce (800 chars < the 1,024 threshold, so one
    # frame unless the loop stalls past a whole window mid-stream).
    assert 1 <= len(stream_events) <= 4
    assert "".join(data["chunk"] for data in stream_events) == "abcd" * 200
    assert stream_events[-1]["text"] == "abcd" * 200
    assert session.streams["out"] == "abcd" * 200
    assert events[-1][0] == "refresh"


def test_failing_stream_flushes_then_errors_then_refreshes() -> None:
    events, session = drive_stream(make_app(["partial ", "text "], fail=True))
    names = [name for name, _data in events]
    stream_events = [data for name, data in events if name == "stream"]
    assert "".join(data["chunk"] for data in stream_events) == "partial text "
    assert names.index("stream") < names.index("error") < names.index("refresh")
    assert session.streams["out"] == "partial text "
