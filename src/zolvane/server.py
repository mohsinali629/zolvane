"""HTTP/WebSocket server for a Zolvane :class:`~zolvane.app.App`.

Wire protocol (Phase 2, as built):

* ``POST /api/sessions`` with JSON body ``{"path": "/"}`` creates a session,
  runs the page builder, and replies ``{"session_id": ..., "tree": ...}``.
* ``GET /api/sessions/{session_id}/tree`` re-renders and returns the
  session's current tree (used by the frontend to restore state after
  a reconnect and to resync streamed text after a sequence gap).
* ``WebSocket /ws/{session_id}`` accepts event messages of the form
  ``{"type": "event", "element_id": "el-2", "event": "click"}`` or
  ``{"type": "event", "element_id": "el-3", "event": "change",
  "value": "Ada"}``. After a successful event the server replies
  ``{"type": "tree", "tree": ..., "effects": [...]}`` with the session's
  fully re-rendered tree plus any one-shot effects (toasts) queued during
  the dispatch. Any failure (unknown element, malformed message, handler
  exception) is answered with ``{"type": "error", "message": ...}``; the
  connection and the server stay alive, and handler tracebacks are logged
  server-side only, never sent to the client. The session is re-validated
  on every message: if it has expired, the server answers with a
  ``session expired`` error and closes the connection instead of
  dispatching.
* Change events always carry a **string** value on the wire. For typed
  inputs (number, slider, checkbox, select) the server coerces and
  validates the string against the element's spec recorded at render
  time; an invalid value is a dispatch error and leaves the stored value
  unchanged. A third event kind, ``close``, is sent by modal dialogs.
* ``GET /`` (and any other non-API path) serves the built frontend from
  ``frontend/dist`` when it exists, and otherwise a placeholder page that
  explains how to build it — never a blank page.
* ``GET /health`` returns ``{"status": "ok"}`` — a liveness check for
  reverse proxies, systemd and Docker healthchecks (Phase 5). It answers
  even when the frontend is not built; it does not check session health.

Phase 4 additions:

* **Protocol 2 (opt-in patch replies).** Session creation accepts an
  optional ``"protocol": 2`` field. Protocol-1 sessions (the default —
  and every pre-Phase-4 client) keep the frozen behaviour above. For
  protocol-2 sessions, an event reply is ``{"type": "patch", "ops":
  [...], "effects": [...]}`` whenever the tree differ
  (:mod:`zolvane.differ`) produces ops whose JSON encoding is smaller
  than the full-tree reply; otherwise the reply is the usual tree
  message. Session creation itself always returns the full tree.
  **Protocol 3** (M2b step 2, ADR 0012) is protocol 2 plus sequenced
  stream delta frames (below); older clients never receive them.
* **Forms.** A ``submit`` event targets a form's submit button and
  carries ``"values"``: a map of input element id -> current string
  value, collected by the frontend from the form subtree. The server
  stores the values, runs each field's ``validate=`` callable, and only
  calls the form's ``on_submit`` when every field passes; failures come
  back as ``error`` props on the failing fields' nodes. A field's
  ``change`` event re-validates it only once it has been validated
  before (it has an error state, or its form has had a submit
  attempt) — before any submit attempt, changing a field never
  produces a validation error.
* **File upload.** ``POST /api/sessions/{session_id}/upload`` accepts
  multipart form data with a ``file`` part and an ``element_id`` field.
  The file is checked against the element's recorded spec (size ->
  413, accept list -> 400) — size in two layers: a Content-Length
  pre-check before the body is parsed, and an exact post-read check —
  held in the session's memory (never persisted or written to a path
  by the framework; the multipart transport may transiently spool
  large parts to a temp file while parsing), and the client then
  sends the usual ``change`` event for the element.
* **Streaming.** ``GET /api/sessions/{session_id}/events`` is an SSE
  channel (``text/event-stream``) for generator handlers running with
  ``stream_into=``. Chunks are coalesced server-side (M2b: one frame
  per 50 ms window or 1,024 pending characters, terminal events flush
  immediately). Protocol-3 ``stream`` events carry sequenced deltas
  ``{"key", "seq", "chunk"}`` — ``seq`` numbers frames per stream key
  from 1 for the session's life, and tree snapshots render the
  published buffer prefix with its ``stream_seq`` so the client can
  apply deltas in order and resync from the tree on any gap.
  Protocol-1/2 sessions keep the legacy ``{"key", "seq", "chunk",
  "text"}`` frame with the full published text. A ``refresh`` event
  (``{"key", "seq", "length"}`` — the terminal published sequence and
  text length, deliberately not the full text: the tree re-fetch it
  triggers is the authoritative resync) tells the client to re-fetch
  the tree when a stream finishes. If a generator *raises*, an
  ``error`` event (``{"key", "message", "seq", "length"}``, generic
  message, no traceback) is published before the ``refresh`` so the
  failure is visible rather than the partial buffer looking final.
  Handlers may be sync, coroutine functions (awaited), or sync
  generator functions (run in a worker thread, chunks published in
  coalesced batches). Async generator handlers are rejected with a
  clear dispatch error.

There is no ``eval``/``exec`` of client data anywhere: incoming messages
are parsed as JSON and validated field by field before dispatch.

Phase 6 hardening (see docs/THREAT_MODEL.md and ADR 0009):

* **Session-creation cap.** ``POST /api/sessions`` refuses new sessions
  with HTTP 503 once the app's ``max_sessions`` live sessions exist
  (expired sessions are reaped before counting).
* **Security headers.** Every HTTP response carries
  ``X-Content-Type-Options: nosniff``, ``Referrer-Policy: no-referrer``
  and a Content-Security-Policy (see :data:`CONTENT_SECURITY_POLICY`).
* **WebSocket origin check.** A WebSocket handshake whose ``Origin``
  header is present and does not match the ``Host`` header is rejected
  (cross-site WebSocket hijacking guard); a missing ``Origin`` (non-
  browser clients) is allowed.
* **Stream limits.** A stream key's buffer is capped at the app's
  ``max_stream_chars`` characters — exceeding it stops the stream and
  publishes the SSE ``error`` event — and at most the app's
  ``max_concurrent_streams`` generator streams run per session.
* **Per-session upload quota.** The total bytes a session holds across
  its uploads are capped at the app's
  ``max_upload_bytes_per_session``; an upload that would cross the cap
  gets HTTP 413.
* **SSE keep-alives are not activity.** The events channel's keep-alive
  comments no longer touch the session, so an idle SSE connection does
  not postpone session expiry; real activity (events, tree fetches,
  uploads, stream progress) still does.

Phase 8 additions (see docs/THREAT_MODEL.md):

* **Dispatch is limited to the rendered tree.** Handlers are registered
  for sink-built elements (children of a closed modal, content of an
  inactive tab) so their positional ids stay stable, but dispatch now
  rejects any element id that is not present in the session's current
  rendered tree — a client cannot invoke a handler it cannot see.
* **API responses are not cacheable.** Responses under ``/api/`` carry
  ``Cache-Control: no-store`` (they embed per-session state); static
  frontend assets are unaffected and stay cacheable.

Phase 9 hardening (see docs/THREAT_MODEL.md):

* **Per-session serialisation.** Each session owns an
  ``asyncio.Lock``; event dispatch and a stream's completion render
  hold it, so two connections sharing one session id (or a dispatch
  racing a stream completion) cannot interleave mutations of the
  session's registries. The lock is never held while a generator
  runs — only around the completion render — so a long stream never
  blocks interaction.
* **Upload early abort.** Beyond the Content-Length pre-check, the
  upload body is now counted at the ASGI receive level as it
  arrives; once it exceeds the largest relevant limit plus the
  multipart overhead allowance, reading stops and the request is
  refused with HTTP 413 — a chunked (no Content-Length) oversize
  body is rejected mid-stream instead of after being consumed.
* **Bounded queues, capped messages.** SSE subscriber queues and the
  stream producer queue are bounded (1000 items); a subscriber that
  does not consume is dropped (its stream ends) rather than blocking
  publishers or growing without bound. WebSocket messages over
  1 MiB are refused with an error reply and a 1009 close.
* **Per-client session cap + HTTP Origin checks.** Session creation
  is additionally capped per client (the app's
  ``max_sessions_per_client``, by direct peer address), and the
  WebSocket handshake's Origin policy now also guards session
  creation and uploads: a mismatched ``Origin`` gets HTTP 403, a
  missing one stays allowed.

M3a auth hook (see ADR 0013):

* When the app sets ``App(auth=...)``, the hook runs at session
  creation (rejection -> HTTP 401, no session created) and the
  returned principal identity is bound to the session. Every
  session-scoped request then re-runs the hook and requires the
  same principal (constant-time comparison): WebSocket handshake
  and every message, SSE connect and keep-alive re-check, upload,
  tree fetch. Rejection or mismatch -> 403 (WebSocket close 1008);
  hook exceptions/invalid returns fail closed with a generic 500.
  A stolen session id without the principal's credentials is
  therefore not enough. With no hook, behaviour is exactly the
  pre-M3a bearer-session model. The framework sets no auth
  cookies; credentials are whatever the hook reads (cookies set by
  a login service/proxy, proxy-injected headers).

M3b session expiry/rotation (see ADR 0014):

* **Idle + absolute expiry.** Sessions expire after
  ``App(session_idle_timeout=...)`` seconds without activity
  (default 1800) and ``App(session_max_lifetime=...)`` seconds
  after creation however active they are (default 86400); either
  bound can be disabled with ``None``. Activity is a validated
  WebSocket event, a tree fetch, a successful upload, or stream
  progress — SSE keep-alives, handshakes and refused requests do
  not count. An expired session is gone (state/uploads/stream
  buffers freed, stream tasks cancelled, WS/SSE channels
  terminated within one watcher poll) and scoped requests answer
  exactly as for an unknown session.
* **Id rotation.** Once an id is
  ``App(session_rotation_interval=...)`` seconds old (default
  3600), the next activity whose response can carry the new id
  (WebSocket reply, tree fetch, upload response) rotates it; state
  and principal binding are preserved and the bundled frontend
  adopts the new id transparently. The old id stays valid as an
  alias for a 60-second grace window (in-flight requests, other
  tabs), then is gone. Rotation never extends the absolute
  lifetime. Reaping is lazy (lookup/creation/cap counts) plus the
  connection watchers — no background thread.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import html
import inspect
import json
import logging
import math
import threading
from collections.abc import Callable, MutableMapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from starlette.applications import Starlette
from starlette.datastructures import MutableHeaders, UploadFile
from starlette.requests import Request
from starlette.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    Response,
    StreamingResponse,
)
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect, WebSocketDisconnected

from zolvane._log_redaction import install_log_redaction, session_correlation_id
from zolvane.app import App, AuthRequest
from zolvane.differ import diff_trees
from zolvane.session import Session, SessionStore, StreamBatcher
from zolvane.session import UploadedFile as StoredUpload

logger = logging.getLogger("zolvane.server")

_EVENT_KINDS = ("click", "change", "close", "submit")

# Element types that accept "change" events.
_INPUT_TYPES = frozenset(
    {
        "text_input",
        "textarea",
        "number_input",
        "select",
        "checkbox",
        "radio_group",
        "switch",
        "slider",
        "file_upload",
    }
)

# A callback that starts a generator handler streaming in the background:
# (session, generator function, stream key) -> None.
StreamStarter = Callable[[Session, Callable[[], Any], str], None]

# Allowance added to an upload element's max_bytes when the upload
# endpoint pre-checks the request's Content-Length: multipart framing
# (boundaries, part headers, the element_id field) travels in the same
# body as the file bytes.
_MULTIPART_OVERHEAD_BYTES = 64 * 1024


# Phase 9 bounds for per-session queues and WebSocket messages.
#
# * ``_MAX_QUEUED_SSE_EVENTS`` — events buffered for one SSE
#   subscriber. A subscriber that lets its queue fill (a client that
#   stopped reading) is dropped by the publisher instead of buffering
#   without bound; see ``publish`` in :func:`create_app`.
# * ``_MAX_PENDING_STREAM_ITEMS`` — chunks in flight between a stream
#   generator's producer thread and its consumer coroutine. The
#   producer blocks on a semaphore rather than queueing without
#   bound, so a fast generator cannot outrun the consumer; the queue
#   itself is sized one larger so the terminal done/error item always
#   fits behind the last chunk.
# * ``_MAX_WEBSOCKET_MESSAGE_BYTES`` — one event message is element
#   ids plus a value; even a large textarea commit is far below
#   1 MiB. Anything bigger is a broken or hostile client and is
#   rejected before it is parsed or stored.
_MAX_QUEUED_SSE_EVENTS = 1000
_MAX_PENDING_STREAM_ITEMS = 1000
_MAX_WEBSOCKET_MESSAGE_BYTES = 1_048_576

# M3b connection watchers: SSE keep-alive cadence, and the maximum
# poll interval for the WebSocket expiry watcher. Expiry of an
# open-but-idle channel is therefore enforced within ~15 s, the
# same bound as M3a SSE auth revocation. Internal constants, not
# public API; tests monkeypatch them instead of sleeping.
_SSE_KEEPALIVE_SECONDS = 15.0
_EXPIRY_POLL_SECONDS = 15.0

# M2b stream batching + sequenced deltas. A generator that yields
# rapidly used to publish one SSE ``stream`` frame per chunk, and
# every frame carried the full accumulated ``text`` — so 1,000
# 4-byte chunks cost 2,068,000 B on the wire (M0-lite fixture,
# ``benchmarks/cost_fixtures.py``), and a producer slower than the
# batch window still paid that quadratic cost. Two steps fix it:
#
# * Step 1 (batching): chunks are coalesced server-side and
#   published as one frame when either bound is hit —
#   ``_STREAM_BATCH_WINDOW_SECONDS`` (at most ~20 frames/s/stream;
#   50 ms is below perceptible text-arrival intervals, and the
#   window is fixed from the first pending chunk, never extended,
#   so a continuous fast stream still flushes every window) or
#   ``_STREAM_BATCH_MAX_CHARS`` pending characters (a burst of
#   large chunks flushes on size instead of waiting).
# * Step 2 (sequenced deltas, ADR 0012): protocol-3 sessions get
#   ``{"key", "seq", "chunk"}`` frames — ``chunk`` is the coalesced
#   delta, ``seq`` numbers frames per stream key from 1,
#   monotonically for the session's life. Tree snapshots render the
#   published buffer prefix with its ``stream_seq``, so the client
#   applies a delta only when it continues its text exactly, and
#   resyncs from the tree on any gap. Protocol-1/2 sessions keep
#   the legacy ``{"key", "seq", "chunk", "text"}`` frame (full
#   published text; older frontends ignore the extra ``seq``), so a
#   cached older frontend against this server degrades to the old
#   behaviour instead of blanking.
#
# Terminal items (done, generator error, buffer cap, cancellation)
# always flush pending text first, immediately — batching never
# delays or reorders them. These are internal tuning constants, not
# public API: no ``App`` option exposes them.
_STREAM_BATCH_WINDOW_SECONDS = 0.05
_STREAM_BATCH_MAX_CHARS = 1024

# Backwards-compatible alias: the batcher lives in zolvane.session
# now (its state is per-session, per-key), but tests and benchmarks
# import it from here.
_StreamBatcher = StreamBatcher

# The publish callback ``create_app`` builds for SSE subscribers:
# (session, event name, data) -> None. It never blocks.
_Publish = Callable[[Session, str, dict[str, Any]], None]


def _flush_stream(session: Session, stream_key: str, publish: _Publish) -> bool:
    """Publish one batched stream frame for ``stream_key``, if pending.

    Assigns the next sequence number and advances the published
    watermark *before* publishing, so a tree snapshot taken after
    this call accounts for the frame even if a subscriber misses
    it — the client's gap detection then resyncs from the snapshot
    instead of silently losing text. Returns True when a frame was
    published. Synchronous and await-free: on the event loop it is
    atomic with respect to chunk appends, which is what keeps every
    frame's chunk a contiguous buffer segment.
    """
    if session.closed:
        # Expired/discarded mid-stream (M3b): buffers are freed and
        # subscribers dropped; never resurrect stream state.
        return False
    state = session.stream_state(stream_key)
    if state.timer is not None:
        timer, state.timer = state.timer, None
        # A timer flushing itself must not cancel itself.
        try:
            current = asyncio.current_task()
        except RuntimeError:
            current = None
        if timer is not current:
            timer.cancel()
    if state.batcher is None:
        return False
    chunk = state.batcher.take()
    if chunk is None:
        return False
    state.seq += 1
    state.published_length += len(chunk)
    if session.protocol >= 3:
        frame: dict[str, Any] = {"key": stream_key, "seq": state.seq, "chunk": chunk}
    else:
        # Legacy frame for protocol-1/2 sessions (older frontends):
        # full published text, as before delta frames existed.
        frame = {
            "key": stream_key,
            "seq": state.seq,
            "chunk": chunk,
            "text": session.streams.get(stream_key, "")[: state.published_length],
        }
    publish(session, "stream", frame)
    return True


def _schedule_stream_flush(
    session: Session, stream_key: str, publish: _Publish, delay: float
) -> None:
    """Arm the batch-window timer for ``stream_key`` (once per batch)."""
    if session.closed:
        return
    state = session.stream_state(stream_key)
    if state.timer is not None:
        return

    async def flush_after_window() -> None:
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            return
        state.timer = None
        try:
            _flush_stream(session, stream_key, publish)
        except Exception:
            logger.exception(
                "stream batch flush failed for session %s",
                session_correlation_id(session.id),
            )

    state.timer = asyncio.ensure_future(flush_after_window())


async def _consume_stream_chunks(
    *,
    session: Session,
    stream_key: str,
    queue: asyncio.Queue[tuple[str, str | None]],
    slots: threading.Semaphore,
    publish: _Publish,
    max_stream_chars: int,
    window_seconds: float = _STREAM_BATCH_WINDOW_SECONDS,
    max_batch_chars: int = _STREAM_BATCH_MAX_CHARS,
) -> tuple[str | None, bool]:
    """Drain one stream's producer queue, publishing batched frames.

    Each chunk is appended to the session's stream buffer as soon
    as it arrives, and to the key's shared batcher (concurrent runs
    into the same key share one batcher/sequence, so frames stay
    contiguous buffer segments in publish order). The SSE
    ``stream`` frame is published when the batcher flushes — the
    window timer, the size bound, or a terminal item. Snapshots
    render only the published prefix (see
    :meth:`Session.stream_snapshot`), so a delta frame always
    continues exactly the text a snapshot at the previous seq
    showed.

    Returns ``(failure, producer_finished)``: ``failure`` is the
    user-visible error message when the stream ended abnormally
    (generator error or buffer cap), else None; ``producer_finished``
    is False only for the buffer-cap cut-short, where the producer
    thread may still be running. Cancellation flushes pending text
    before propagating, so a cancelled stream never swallows chunks
    already appended to the buffer. (A subscriber dropped for not
    reading can still miss the terminal ``error`` event — the
    pre-existing Phase 9 behaviour; batching reduces frame count, so
    it makes that drop less likely, not more, and the sequenced
    frames plus the refresh resync recover the text.)
    """
    loop = asyncio.get_running_loop()
    state = session.stream_state(stream_key)
    if state.batcher is None:
        state.batcher = StreamBatcher(window_seconds, max_batch_chars)
    batcher = state.batcher

    def flush() -> None:
        _flush_stream(session, stream_key, publish)

    def add_pending(chunk: str) -> None:
        if batcher.add(chunk, loop.time()):
            flush()
        elif state.timer is None:
            remaining = batcher.timeout(loop.time())
            _schedule_stream_flush(
                session,
                stream_key,
                publish,
                window_seconds if remaining is None else remaining,
            )

    try:
        while True:
            kind, chunk = await queue.get()
            if kind == "error":
                flush()
                return (
                    "The stream failed before it finished. The text shown so far is incomplete.",
                    True,
                )
            if kind != "chunk" or chunk is None:
                flush()
                return None, True
            # A chunk item leaves the queue: free its backpressure
            # slot so the producer may hand over one more (Phase 9).
            slots.release()
            if not batcher.pending:
                # Reconcile the watermark with any buffer change made
                # outside the streaming machinery while idle, so the
                # next delta continues the snapshot text exactly.
                state.published_length = len(session.streams.get(stream_key, ""))
            if session.closed:
                # Expired/discarded while streaming (M3b): the
                # session's state is freed; stop consuming instead
                # of rebuilding buffers on a dead session.
                return None, False
            previous = session.streams.get(stream_key, "")
            buffer = previous + chunk
            if len(buffer) > max_stream_chars:
                buffer = buffer[:max_stream_chars]
                session.streams[stream_key] = buffer
                if state.published_length > len(buffer):
                    state.published_length = len(buffer)
                # Publish only the part of the chunk that survived
                # truncation (coalesced with any pending chunks), so
                # the delta always produces the published text.
                surviving = buffer[len(previous) :] if len(previous) <= len(buffer) else ""
                add_pending(surviving)
                flush()
                return (
                    "The stream was stopped because it exceeded the maximum "
                    f"length of {max_stream_chars} characters. "
                    "The text shown so far is incomplete.",
                    False,
                )
            session.streams[stream_key] = buffer
            # Stream progress is activity (M3b, ADR 0014): a
            # generator actively yielding keeps its session from
            # idle-expiring; the absolute lifetime still caps it.
            # A generator blocked between yields does not touch.
            session.touch()
            add_pending(chunk)
    except asyncio.CancelledError:
        flush()
        raise


class _BodyTooLargeError(Exception):
    """The request body crossed the upload endpoint's byte cap mid-stream."""


def _receive_with_limit(receive: Receive, limit: int) -> Receive:
    """Wrap an ASGI receive channel with a cumulative byte cap (Phase 9).

    Each ``http.request`` message's body bytes are counted as they
    arrive; the moment the running total crosses ``limit``,
    :class:`_BodyTooLargeError` is raised into the consumer (the
    multipart form parser) instead of delivering the message — the
    rest of the body is never read. This is what makes oversize
    *chunked* uploads (no Content-Length for the pre-check to reject)
    abort early instead of being consumed in full before the exact
    post-read check refuses them.
    """
    received = 0

    async def limited_receive() -> Message:
        nonlocal received
        message: Message = await receive()
        if message["type"] == "http.request":
            received += len(message.get("body", b""))
            if received > limit:
                raise _BodyTooLargeError(f"request body exceeded {limit} bytes while streaming")
        return message

    return limited_receive


# Content-Security-Policy for every HTTP response (Phase 6). The policy
# is deliberately the strongest one the built frontend actually works
# under — verified by the test suite driving the app with the headers
# present:
#
# * ``default-src 'self'`` — everything (scripts, styles, images,
#   connections) is same-origin by default; assets are self-hosted and
#   bundled, never loaded from a CDN.
# * ``script-src 'self'`` — the bundle plus the tiny external theme
#   boot script (``theme-init.js``, served same-origin). No inline
#   scripts anywhere in the frontend, so no ``'unsafe-inline'`` and no
#   hashes are needed here.
# * ``style-src 'self' 'unsafe-inline'`` — stylesheets are same-origin,
#   but React sets per-element ``style`` attributes (the renderer's
#   ``styleFor`` output and the progress bar's width), and CSP has no
#   narrower switch for style *attributes* than ``'unsafe-inline'``.
#   This is the one deliberate relaxation; style attributes cannot
#   execute script.
# * ``img-src 'self' data:`` — app images are same-origin; ``data:``
#   covers inline data-URI images (the gallery example uses one).
# * ``connect-src 'self'`` — fetch/WebSocket/SSE traffic is same-origin
#   (``'self'`` covers ``ws:``/``wss:`` to the same host).
# * ``object-src 'none'``, ``base-uri 'self'``,
#   ``frame-ancestors 'self'`` (same-origin embedding — the common
#   internal-dashboard case — still works; cross-origin framing is
#   blocked), ``form-action 'self'``.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'self'; "
    "form-action 'self'"
)

# ASGI callable types for the middleware below (kept local and loose:
# the middleware only forwards the three ASGI arguments).
Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Any]
Send = Callable[[Message], Any]
ASGIApp = Callable[[Scope, Receive, Send], Any]


class SecurityHeadersMiddleware:
    """ASGI middleware adding the Phase 6 security headers.

    Applied to HTTP responses only (headers are meaningless on the
    WebSocket handshake's success path — that channel is protected by
    the origin check instead). Existing header values set by the app
    or by Starlette are never overwritten (``setdefault`` semantics).

    Phase 8: responses under ``/api/`` also get ``Cache-Control:
    no-store`` — they embed per-session state (trees, session ids in
    payloads) and must not be stored by browsers or intermediaries.
    Static frontend assets are deliberately not covered: they are
    content-stable files and stay cacheable.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("x-content-type-options", "nosniff")
                headers.setdefault("referrer-policy", "no-referrer")
                headers.setdefault("content-security-policy", CONTENT_SECURITY_POLICY)
                # Under a subpath mount (or a root_path proxy) the
                # scope path carries the prefix; compare the path
                # relative to root_path so API responses keep
                # no-store when mounted, e.g. /ui/api/sessions.
                path = str(scope.get("path", ""))
                root_path = str(scope.get("root_path", "") or "")
                if root_path and path.startswith(root_path):
                    path = path[len(root_path) :]
                if path.startswith("/api/"):
                    headers.setdefault("cache-control", "no-store")
            await send(message)

        await self.app(scope, receive, send_with_headers)


class DispatchError(Exception):
    """A client-visible dispatch problem (unknown element, wrong event...)."""


@dataclass(frozen=True)
class EventMessage:
    """A validated client event message."""

    element_id: str
    event: str
    value: str | None = None
    # For "submit" events: input element id -> current string value,
    # collected by the frontend from the form subtree.
    values: dict[str, str] | None = None


def validate_event_message(data: Any) -> EventMessage:
    """Validate a decoded JSON message; raises :class:`ValueError` if bad."""
    if not isinstance(data, dict):
        raise ValueError("message must be a JSON object")
    if data.get("type") != "event":
        raise ValueError("message 'type' must be 'event'")
    element_id = data.get("element_id")
    if not isinstance(element_id, str) or not element_id:
        raise ValueError("'element_id' must be a non-empty string")
    event = data.get("event")
    if event not in _EVENT_KINDS:
        raise ValueError("'event' must be 'click', 'change', 'close' or 'submit'")
    value = data.get("value")
    if value is not None and not isinstance(value, str):
        raise ValueError("'value' must be a string")
    if event == "change" and value is None:
        raise ValueError("'change' events must carry a string 'value'")
    values = data.get("values")
    if values is not None and (
        not isinstance(values, dict)
        or not all(isinstance(k, str) and isinstance(v, str) for k, v in values.items())
    ):
        raise ValueError("'values' must be an object mapping element ids to string values")
    return EventMessage(element_id=element_id, event=event, value=value, values=values)


def _parse_number(raw: str, element_id: str) -> int | float:
    """Parse a wire string to int/float; DispatchError if not numeric.

    Non-finite results are rejected: ``nan``/``inf``/``-inf`` literals and
    values that overflow a float (e.g. ``1e999`` or a several-hundred-digit
    integer) raise :class:`DispatchError`. A stored NaN/Infinity would
    poison the session — it is not strict JSON and would make every later
    tree reply unserialisable for strict clients.
    """
    text = raw.strip()
    try:
        value = int(text)
    except ValueError:
        pass
    else:
        try:
            float(value)
        except OverflowError:
            raise DispatchError(
                f"element {element_id!r} expects a finite numeric value, got {raw!r}"
            ) from None
        return value
    try:
        result = float(text)
    except ValueError:
        raise DispatchError(
            f"element {element_id!r} expects a numeric value, got {raw!r}"
        ) from None
    if not math.isfinite(result):
        raise DispatchError(f"element {element_id!r} expects a finite numeric value, got {raw!r}")
    return result


def coerce_change_value(session: Session, message: EventMessage, element_type: str) -> Any:
    """Coerce a change event's string value to the element's Python type.

    Validation is driven by the input spec recorded at render time:
    numbers must parse, checkboxes must be ``"true"``/``"false"``, select
    values must be among the options, slider values are clamped into
    range. Raises :class:`DispatchError` for invalid values.
    """
    raw = message.value
    if raw is None:  # guarded by validation; kept for type checkers
        raise DispatchError("'change' events must carry a string 'value'")
    spec = session.input_specs.get(message.element_id, {})
    if element_type == "file_upload":
        # The file itself arrived via the upload endpoint; the change
        # event only confirms it. The stored value is the metadata dict.
        if message.element_id not in session.uploads:
            raise DispatchError(f"no file has been uploaded for element {message.element_id!r}")
        return session.inputs.get(message.element_id)
    if element_type in ("text_input", "textarea"):
        return raw
    if element_type == "number_input":
        return _parse_number(raw, message.element_id)
    if element_type == "slider":
        value = float(_parse_number(raw, message.element_id))
        low = float(spec.get("min", 0))
        high = float(spec.get("max", 100))
        value = min(max(value, low), high)
        if value.is_integer() and float(low).is_integer() and float(high).is_integer():
            return int(value)
        return value
    if element_type in ("checkbox", "switch"):
        if raw == "true":
            return True
        if raw == "false":
            return False
        raise DispatchError(
            f"element {message.element_id!r} expects 'true' or 'false', got {raw!r}"
        )
    if element_type in ("select", "radio_group"):
        options = spec.get("options", [])
        if raw not in options:
            raise DispatchError(f"value {raw!r} is not an option of element {message.element_id!r}")
        if raw in spec.get("disabled_options", []):
            # A disabled radio option renders in the tree but must
            # not be selectable by a crafted client (ADR 0018).
            raise DispatchError(
                f"value {raw!r} is a disabled option of element {message.element_id!r}"
            )
        return raw
    raise DispatchError(f"element {message.element_id!r} does not accept 'change' events")


def _find_node(tree: dict[str, Any] | None, element_id: str) -> dict[str, Any] | None:
    """Find a node by id in a UI tree (recursive), or ``None``."""
    if tree is None:
        return None
    stack: list[dict[str, Any]] = list(tree.get("children", []))
    while stack:
        node = stack.pop()
        if node.get("id") == element_id:
            return node
        stack.extend(node.get("children", []))
    return None


def _rendered_ids(tree: dict[str, Any] | None) -> set[str]:
    """All element ids present in a rendered tree (recursive).

    Dispatch validates against this set (Phase 8): handlers are
    registered for sink-built elements too (children of a closed
    modal, content of an inactive tab), but only ids present in the
    session's current tree — the ids a client can actually see — may
    be dispatched to. The root ``page`` node carries no id; every
    element node below it does.
    """
    ids: set[str] = set()
    if tree is None:
        return ids
    stack: list[dict[str, Any]] = [tree]
    while stack:
        node = stack.pop()
        node_id = node.get("id")
        if isinstance(node_id, str):
            ids.add(node_id)
        stack.extend(node.get("children", []))
    return ids


def _current_value(session: Session, element_id: str) -> Any:
    """The element's current value: the stored input value if one has
    been committed, otherwise the value in the session's current tree."""
    if element_id in session.inputs:
        return session.inputs[element_id]
    node = _find_node(session.tree, element_id)
    if node is not None:
        value: Any = node.get("props", {}).get("value")
        return value
    return None


def _run_validator(session: Session, element_id: str) -> str | None:
    """Run the element's ``validate=`` callable on its current value.

    Returns the error message, or ``None`` when the field has no
    validator or the value passes. A validator that raises is treated
    as a failing validator whose message is the exception's text —
    a buggy validator must not crash dispatch.
    """
    validate = session.input_specs.get(element_id, {}).get("validate")
    if validate is None:
        return None
    try:
        result = validate(_current_value(session, element_id))
    except Exception as exc:  # a validator bug becomes a field error
        return str(exc) or exc.__class__.__name__
    return result if isinstance(result, str) else None


def _apply_field_validation(session: Session, element_id: str) -> None:
    """Validate one field and record/clear its error on the session."""
    error = _run_validator(session, element_id)
    if error is not None:
        session.form_errors[element_id] = error
    else:
        session.form_errors.pop(element_id, None)


async def _invoke_handler(handler: Callable[[], Any]) -> None:
    """Run a zero-arg handler; await it if it is a coroutine function."""
    result = handler()
    if inspect.isawaitable(result):
        await result


async def _dispatch_submit(app: App, session: Session, message: EventMessage) -> dict[str, Any]:
    """Run a form ``submit`` event (Phase 4 forms).

    1. Store every pending value the client collected from the form
       subtree (coerced per element spec; coercion failures become
       field errors, not dispatch errors). Only fields present in the
       rendered tree take part: sink-built fields (closed modal,
       inactive tab) are registered but not visible, so their payload
       values are ignored and their validators do not run.
    2. Re-render, then run each field's validator on its fresh value.
    3. If any field fails: record the errors (they attach to the nodes
       at render) and return the tree WITHOUT calling ``on_submit``.
    4. Otherwise clear the fields' errors, call ``on_submit`` (awaited
       if async) and return the re-rendered tree.
    """
    form_id = session.submit_forms.get(message.element_id)
    if form_id is None:
        raise DispatchError(f"element {message.element_id!r} is not a form submit button")
    form = session.forms.get(form_id)
    if form is None:
        raise DispatchError("the form is no longer part of the page")
    # Only fields present in the rendered tree take part in a submit
    # (Phase 8, submit-payload gap): a field built into a sink — inside
    # a closed modal or an inactive tab — is registered as a form field
    # so its id stays stable, but a client cannot see it, so a crafted
    # submit must not be able to write its value or have its validator
    # run. Such payload values are silently ignored, matching how this
    # function already treats values for ids that are not form fields,
    # disabled fields, and file-upload fields: skipped, never an error.
    fields = [field_id for field_id in form["fields"] if field_id in _rendered_ids(session.tree)]
    # A submit attempt validates every (rendered) field of the form.
    # From now on, each field's `change` events re-validate it
    # (clearing or updating its error) — see the validation gating in
    # dispatch_event_async.
    session.submitted_forms.add(form_id)
    session.validated_fields.update(fields)
    pending = message.values or {}
    coercion_errors: dict[str, str] = {}
    for field_id in fields:
        if field_id not in pending:
            continue
        field_type = session.elements.get(field_id)
        if field_type is None or field_type == "file_upload":
            continue  # uploads arrive via the upload endpoint, not values
        if session.input_specs.get(field_id, {}).get("disabled"):
            continue
        try:
            session.inputs[field_id] = coerce_change_value(
                session, EventMessage(field_id, "change", pending[field_id]), field_type
            )
        except DispatchError as exc:
            coercion_errors[field_id] = str(exc)
    app.render(session)
    form = session.forms.get(form_id)
    if form is None:
        raise DispatchError("the form is no longer part of the page")
    # Re-filter against the fresh tree (same rule as above): validation
    # covers exactly the fields the client could see at submit time.
    fields = [field_id for field_id in form["fields"] if field_id in _rendered_ids(session.tree)]
    errors: dict[str, str] = {}
    for field_id in fields:
        if field_id in coercion_errors:
            errors[field_id] = coercion_errors[field_id]
            continue
        error = _run_validator(session, field_id)
        if error is not None:
            errors[field_id] = error
    if errors:
        for field_id in fields:
            if field_id in errors:
                session.form_errors[field_id] = errors[field_id]
            else:
                session.form_errors.pop(field_id, None)
        return app.render(session)
    for field_id in fields:
        session.form_errors.pop(field_id, None)
    on_submit = form["on_submit"]
    if inspect.isgeneratorfunction(on_submit) or inspect.isasyncgenfunction(on_submit):
        raise DispatchError("a form's on_submit must not be a generator function")
    await _invoke_handler(on_submit)
    return app.render(session)


async def dispatch_event_async(
    app: App,
    session: Session,
    message: EventMessage,
    *,
    start_stream: StreamStarter | None = None,
) -> dict[str, Any]:
    """Run one validated event against ``session`` and return the new tree.

    This is the server's dispatch path (Phase 4): handlers may be plain
    callables, coroutine functions (awaited), or — for ``click`` —
    generator functions registered with ``stream_into=``, which are
    handed to ``start_stream`` to run in the background while this
    dispatch returns the current tree immediately. Async generator
    handlers are rejected with a clear :class:`DispatchError`.

    Raises :class:`DispatchError` for client-visible problems. Exceptions
    raised by user handlers or builders propagate to the caller, which
    logs them and answers with a generic error.

    Phase 8: an element id that is registered but absent from the
    session's current rendered tree is rejected. Sink-built elements
    (children of a closed modal, content of an inactive tab) register
    handlers so their ids stay stable, but they are not rendered —
    and a client must not be able to invoke handlers it cannot see,
    since positional ids are guessable.

    Phase 9: the whole dispatch runs under the session's lock (see
    :class:`zolvane.session.Session`), so dispatches against one
    session are serialised even across WebSocket connections and
    against a stream's completion render. Nothing inside the locked
    section dispatches again (handlers are user callables with no
    access to dispatch, and ``start_stream`` only *starts* the
    background task), so the non-reentrant lock cannot deadlock.
    """
    async with session.lock:
        return await _dispatch_event_locked(app, session, message, start_stream=start_stream)


async def _dispatch_event_locked(
    app: App,
    session: Session,
    message: EventMessage,
    *,
    start_stream: StreamStarter | None = None,
) -> dict[str, Any]:
    """The body of :func:`dispatch_event_async`, run under the session lock."""
    element_type = session.elements.get(message.element_id)
    if element_type is None:
        raise DispatchError(f"unknown element {message.element_id!r}")
    if message.element_id not in _rendered_ids(session.tree):
        raise DispatchError(f"element {message.element_id!r} is not in the current tree")

    if message.event == "submit":
        return await _dispatch_submit(app, session, message)

    if message.event == "change":
        if element_type not in _INPUT_TYPES:
            raise DispatchError(f"element {message.element_id!r} does not accept 'change' events")
        if session.input_specs.get(message.element_id, {}).get("disabled"):
            # Disabled inputs are enforced server-side, not just rendered
            # disabled: a crafted client must not be able to write to one.
            raise DispatchError(f"element {message.element_id!r} is disabled")
        coerced = coerce_change_value(session, message, element_type)
        # 1. Store the new (coerced) value, 2. re-render so the handler
        # registry is rebuilt with closures that see the new value,
        # 3. re-validate the field — but only once it has been
        # validated before (validation gating: the field already has
        # an error state, or its form has had a submit attempt, which
        # records the field in `session.validated_fields`); before any
        # submit attempt a change must NOT produce a validation error,
        # 4. run on_change if the fresh registry has one, 5. re-render
        # and return the tree.
        session.inputs[message.element_id] = coerced
        app.render(session)
        if (
            message.element_id in session.validated_fields
            or message.element_id in session.form_errors
        ):
            _apply_field_validation(session, message.element_id)
        handler = session.handlers.get(message.element_id, {}).get("change")
        if handler is not None:
            await _invoke_handler(handler)
        return app.render(session)

    # "click" and "close" both dispatch to a registered zero-arg handler.
    handler = session.handlers.get(message.element_id, {}).get(message.event)
    if handler is None:
        raise DispatchError(
            f"element {message.element_id!r} does not accept {message.event!r} events"
        )
    if inspect.isasyncgenfunction(handler):
        raise DispatchError(
            "async generator handlers are not supported; use a synchronous "
            "generator function with stream_into=... instead"
        )
    if inspect.isgeneratorfunction(handler):
        stream_key = session.stream_targets.get(message.element_id)
        if stream_key is None:
            raise DispatchError(
                f"generator handler for element {message.element_id!r} has no "
                "stream target (register it with stream_into=...)"
            )
        if start_stream is None:
            raise DispatchError(
                "generator handlers stream through the server; they cannot "
                "run in direct (synchronous) dispatch"
            )
        start_stream(session, handler, stream_key)
        return app.render(session)
    await _invoke_handler(handler)
    return app.render(session)


def dispatch_event(app: App, session: Session, message: EventMessage) -> dict[str, Any]:
    """Synchronous dispatch (the frozen Phase 2/3 entry point).

    Runs :func:`dispatch_event_async` to completion on a fresh event
    loop. Sync handlers behave exactly as before; coroutine handlers
    are awaited by that loop. Generator (streaming) handlers cannot run
    here — they need the server's background-task machinery — and raise
    :class:`DispatchError`. Calling this from inside a running event
    loop also raises :class:`DispatchError`; async callers should use
    :func:`dispatch_event_async` directly.

    If the session's dispatch lock is already held — by an async
    dispatch running on another thread's event loop — this raises
    :class:`DispatchError` immediately instead of waiting: an
    ``asyncio.Lock`` wakeup cannot cross loops, so waiting here could
    hang forever, even past the holder's release. The check is a
    fail-fast guard, not a synchronisation primitive: a dispatch that
    starts on another thread in the instant between the check and the
    wait can still block, so mixing sync and async dispatch against
    one session from multiple threads is unsupported either way.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        if session.lock.locked():
            raise DispatchError(
                "the session is busy with a dispatch on another thread or "
                "event loop; dispatch_event() cannot wait on the session "
                "lock across loops — use dispatch_event_async() from "
                "async code instead"
            ) from None
        return asyncio.run(dispatch_event_async(app, session, message))
    raise DispatchError(
        "dispatch_event() cannot be called from a running event loop; "
        "use dispatch_event_async() instead"
    )


def _placeholder_html(app_title: str) -> str:
    title = html.escape(app_title)
    return f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>{title} — Zolvane</title></head>
<body style="font-family: system-ui, sans-serif; margin: 2rem; line-height: 1.5">
<h1>{title}</h1>
<p><strong>The Zolvane server is running</strong>, but the browser frontend
has not been built yet, so the styled UI cannot be served.</p>
<p>Build it once (Node is needed only for this framework-development step,
never to run a packaged app):</p>
<pre>cd frontend
npm install
npm run build</pre>
<p>Then reload this page. The JSON API is already available, e.g.
<code>POST /api/sessions</code> with body <code>{{"path": "/"}}</code>.</p>
</body>
</html>"""


def _mounted_index_html(index_html: str, root_path: str) -> str:
    """Rewrite the built ``index.html`` for a subpath mount.

    The Vite build emits root-absolute asset references
    (``/assets/...``, ``/theme-init.js``), which 404 when the ASGI
    app is mounted under a prefix (Starlette/FastAPI ``Mount``) or
    served behind a proxy that sets ``root_path``. Prefix those
    references with ``root_path`` and tell the frontend the prefix
    via a ``zv-base`` meta tag (an inline script would break the
    ``script-src 'self'`` CSP), so its API/WebSocket/SSE/upload
    URLs are built under the same prefix. ``root_path`` is escaped
    for attribute context; it comes from the mount/proxy config,
    never from the request line.
    """
    base = root_path.rstrip("/")
    # Mirror the frontend's resolveBase validation: only a plain
    # absolute path may prefix asset refs. A protocol-relative or
    # scheme-bearing root_path (operator misconfiguration) must not
    # rewrite the shell to another host.
    if (
        not base
        or not base.startswith("/")
        or base.startswith("//")
        or "://" in base
        or "\\" in base
    ):
        return index_html
    escaped = html.escape(base, quote=True)
    rewritten = index_html.replace('src="/', f'src="{escaped}/').replace(
        'href="/', f'href="{escaped}/'
    )
    meta = f'<meta name="zv-base" content="{escaped}" />'
    if "<head>" in rewritten:
        return rewritten.replace("<head>", f"<head>\n    {meta}", 1)
    return meta + rewritten


def _discover_frontend_dist() -> Path | None:
    """Locate a built frontend: packaged ``static/`` first, then the repo's
    ``frontend/dist`` for editable/development installs."""
    package_dir = Path(__file__).resolve().parent
    candidates = [
        package_dir / "static",
        package_dir.parents[1] / "frontend" / "dist",
    ]
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate
    return None


def _accepts_file(accept: str | None, filename: str, content_type: str) -> bool:
    """Check a file against a ``file_upload`` element's ``accept`` list.

    Tokens are file extensions (``".txt"``), exact MIME types
    (``"text/plain"``), MIME prefixes (``"image/*"``) or ``"*"``.
    ``None``/empty accepts everything (``accept`` is a hint that the
    server enforces only when the author set it).
    """
    if not accept:
        return True
    tokens = [token.strip() for token in accept.split(",") if token.strip()]
    if not tokens:
        return True
    lowered_name = filename.lower()
    for token in tokens:
        if token in ("*", "*/*"):
            return True
        if token.startswith(".") and lowered_name.endswith(token.lower()):
            return True
        if token.endswith("/*") and content_type.startswith(token[:-1]):
            return True
        if token == content_type:
            return True
    return False


def _origin_matches_host(origin: str | None, host: str) -> bool:
    """The shared Origin policy for handshakes and state-creating HTTP.

    Browsers always send an ``Origin`` header on WebSocket handshakes
    and on POSTs, and a page from another origin must not be able to
    use the visitor's ambient authority against this server. The rule
    (Phase 6 for the WebSocket handshake; Phase 9 extended to the
    HTTP session-creation and upload endpoints):

    * a *missing* Origin (non-browser clients — CLIs, tests, native
      apps, server-to-server calls) is allowed: those clients have no
      ambient-authority problem;
    * a present Origin must have exactly the Host as its authority
      (compared case-insensitively; the scheme is not compared, the
      same relaxation the WebSocket check has always applied);
    * an unparseable Origin (e.g. a malformed IPv6 literal such as
      ``"http://[::1"``) cannot be verified and counts as a mismatch
      — a clean refusal, never an exception.
    """
    if origin is None:
        return True
    try:
        return urlsplit(origin).netloc.lower() == host.lower()
    except ValueError:
        return False


# Principal identities longer than this are treated as a hook bug
# and fail closed: a principal is an identity string (user id,
# subject claim), not a token or a profile blob.
_MAX_PRINCIPAL_CHARS = 1024


def _auth_request(
    method: str,
    path: str,
    headers: Any,
    cookies: Any,
    client_host: str | None,
) -> AuthRequest:
    """Build the hook's request view from a Starlette request/socket.

    Header names are lower-cased for the hook's case-insensitive
    lookup; values pass through untouched (they may be credentials —
    never logged here).
    """
    return AuthRequest(
        method=method,
        path=path,
        headers={str(name).lower(): str(value) for name, value in headers.items()},
        cookies={str(name): str(value) for name, value in cookies.items()},
        client_host=client_host,
    )


async def _run_auth_hook(
    zolvane_app: App, auth_request: AuthRequest
) -> tuple[str | None, int | None]:
    """Run the app's auth hook; return ``(principal, error_status)``.

    ``error_status`` is None on success — including the no-hook case,
    where ``principal`` is None and every caller proceeds exactly as
    before M3a. Rejection (hook returns None/False) is 401 here;
    session-scoped callers translate it to 403. Hook exceptions and
    invalid returns (True, non-strings, empty/over-long strings)
    fail closed as 500: a buggy hook must never authenticate
    anyone. Only the exception *type* is logged — exception text
    and request headers/cookies may carry credentials.
    """
    hook = zolvane_app.auth
    if hook is None:
        return None, None
    try:
        result = hook(auth_request)
        if inspect.isawaitable(result):
            result = await result
    except Exception as exc:
        logger.error(
            "auth hook raised %s for %s %s; failing closed",
            type(exc).__name__,
            auth_request.method,
            auth_request.path,
        )
        return None, 500
    if result is None or result is False:
        return None, 401
    if not isinstance(result, str) or not result or len(result) > _MAX_PRINCIPAL_CHARS:
        logger.error(
            "auth hook returned an invalid principal (%s) for %s %s; failing closed",
            type(result).__name__,
            auth_request.method,
            auth_request.path,
        )
        return None, 500
    return result, None


async def _authenticate_scoped(
    zolvane_app: App, auth_request: AuthRequest
) -> tuple[str | None, int | None]:
    """Authenticate a session-scoped request (M3a).

    Like :func:`_run_auth_hook`, but rejection is 403, not 401: the
    caller presented a session id, and the refusal must not
    distinguish "no credentials" from "wrong principal" (see
    :func:`_binding_ok`). Runs before the session lookup so an
    unauthenticated caller gets the same refusal for known and
    unknown ids alike. No-hook apps return ``(None, None)``.
    """
    principal, error = await _run_auth_hook(zolvane_app, auth_request)
    if error == 401:
        return None, 403
    return principal, error


def _binding_ok(principal: str | None, session: Session) -> bool:
    """Whether ``principal`` may use ``session`` (M3a).

    ``principal`` is None only for no-hook apps, where every
    session is unbound and the bearer model applies unchanged.
    With a hook, the session must carry a principal and the
    comparison is constant-time.
    """
    if principal is None:
        return True
    if session.principal is None:
        return False
    return hmac.compare_digest(principal.encode("utf-8"), session.principal.encode("utf-8"))


def _auth_refusal(status: int) -> JSONResponse:
    """The generic refusal body for auth failures (no detail leaks)."""
    if status == 500:
        return JSONResponse({"error": "internal error"}, status_code=500)
    return JSONResponse({"error": "forbidden"}, status_code=status)


def create_app(
    zolvane_app: App,
    *,
    session_store: SessionStore | None = None,
    frontend_dist: Path | None = None,
) -> SecurityHeadersMiddleware:
    """Build the ASGI app serving ``zolvane_app``.

    The returned callable is the Starlette application wrapped in
    :class:`SecurityHeadersMiddleware` (Phase 6), so every HTTP
    response carries the security headers.
    """
    # M1b: session ids are bearer credentials in request paths;
    # keep them out of uvicorn/app logs (see _log_redaction).
    install_log_redaction()
    # M3b: the store carries the app's lifetime policy. An
    # explicitly passed store (tests, tools) keeps its own policy.
    store = (
        session_store
        if session_store is not None
        else SessionStore(
            idle_timeout=zolvane_app.session_idle_timeout,
            max_lifetime=zolvane_app.session_max_lifetime,
            rotation_interval=zolvane_app.session_rotation_interval,
        )
    )
    dist = frontend_dist if frontend_dist is not None else _discover_frontend_dist()

    # -- streaming machinery (Phase 4) -------------------------------------
    # Background stream tasks are owned by this server instance; a strong
    # reference is kept until each task finishes so it cannot be garbage
    # collected mid-stream.
    stream_tasks: set[asyncio.Task[None]] = set()

    def publish(session: Session, event: str, data: dict[str, Any]) -> None:
        """Deliver one SSE event to every live subscriber of ``session``.

        Phase 9: subscriber queues are bounded
        (``_MAX_QUEUED_SSE_EVENTS``). A subscriber whose queue is
        full — a client that stopped reading — is dropped: removed
        from the set, and woken (one queued event is discarded to
        make room for one more) so its event stream notices it is no
        longer subscribed and closes promptly instead of at the next
        keep-alive. Publishers never block on a slow consumer, and
        no subscriber can buffer events without bound. The dropped
        client's EventSource reconnects on its own and re-syncs from
        the session's current tree, so the visible cost of a drop is
        a reconnect, not lost state.
        """
        if session.closed:
            return
        for queue in list(session.sse_queues):
            try:
                queue.put_nowait((event, data))
            except asyncio.QueueFull:
                session.sse_queues.discard(queue)
                with contextlib.suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
                with contextlib.suppress(asyncio.QueueFull):
                    queue.put_nowait((event, data))

    async def run_stream(session: Session, gen_fn: Callable[[], Any], stream_key: str) -> None:
        """Run one generator handler, publishing chunks over SSE.

        The sync generator runs in a worker thread (``asyncio.to_thread``)
        so a slow generator — including one that sleeps between chunks —
        never blocks the event loop; chunks cross back via
        ``call_soon_threadsafe`` into a queue this coroutine drains.
        Each chunk is appended to the session's stream buffer as it
        arrives; ``stream`` events are published in coalesced batches
        (M2b: one frame per 50 ms window or 1,024 pending characters,
        whichever first — see :func:`_consume_stream_chunks`). When
        the generator finishes,
        the page is re-rendered (so the session's tree holds the full
        text) and a ``refresh`` event tells clients to re-fetch it.
        If the generator *raises*, an ``error`` event (``{"key",
        "message"}``, generic — no traceback) is published before the
        ``refresh``, so the failure is visible in the client's error
        banner instead of the partial buffer silently looking final.

        Phase 6 limits: the accumulated buffer for ``stream_key`` is
        capped at the app's ``max_stream_chars``. A chunk that would
        cross the cap is truncated to it, the truncated text is
        flushed as a final ``stream`` event, the producer thread is
        told to stop, and the stream ends with an ``error`` event
        (the buffer-cap message) before the ``refresh`` — the same
        visible-failure channel as a generator exception. A Python
        thread cannot be killed, so a generator blocked in one long
        computation between yields finishes that step first; the stop
        flag is honoured at the next chunk boundary.
        """
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[str, str | None]] = asyncio.Queue(
            maxsize=_MAX_PENDING_STREAM_ITEMS + 1
        )
        stop = threading.Event()
        # Backpressure (Phase 9): the producer thread acquires one of
        # ``_MAX_PENDING_STREAM_ITEMS`` slots before handing over each
        # chunk, and the consumer releases the slot as it takes the
        # chunk off the queue — so at most that many chunks are ever
        # in flight, however fast the generator yields and however
        # slow the consumer is. The queue's own capacity is one
        # larger, reserving room for the terminal done/error item
        # behind the last chunk, so ``put_nowait`` in ``_offer`` can
        # never actually fill it. Blocking happens only in the
        # producer's own thread — never on the event loop and never
        # for other sessions — and the acquire polls the stop flag so
        # a cut-short stream never leaves the thread blocked.
        slots = threading.Semaphore(_MAX_PENDING_STREAM_ITEMS)

        def _offer(item: tuple[str, str | None]) -> None:
            """Enqueue one producer item (runs on the event loop)."""
            try:
                queue.put_nowait(item)
            except asyncio.QueueFull:
                # Unreachable by construction (see the semaphore
                # above); if it ever happened, a wedged consumer
                # would be worse than a failed stream: stop the
                # producer and make room for a terminal error item
                # so the consumer wakes and ends the stream.
                stop.set()
                logger.error(
                    "stream queue overflow for session %s; ending the stream",
                    session_correlation_id(session.id),
                )
                with contextlib.suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
                queue.put_nowait(("error", None))

        def produce() -> None:
            try:
                for chunk in gen_fn():
                    if stop.is_set():
                        return
                    if not isinstance(chunk, str):
                        raise TypeError(
                            f"stream generators must yield strings, got {type(chunk).__name__}"
                        )
                    while not slots.acquire(timeout=0.05):
                        if stop.is_set():
                            return
                    if stop.is_set():
                        slots.release()
                        return
                    loop.call_soon_threadsafe(_offer, ("chunk", chunk))
            except Exception:
                logger.exception(
                    "stream generator failed for session %s", session_correlation_id(session.id)
                )
                loop.call_soon_threadsafe(_offer, ("error", None))
            else:
                loop.call_soon_threadsafe(_offer, ("done", None))

        def log_producer_failure(task: asyncio.Task[None]) -> None:
            if not task.cancelled():
                exc = task.exception()
                if exc is not None:
                    logger.error(
                        "stream producer failed for session %s: %r",
                        session_correlation_id(session.id),
                        exc,
                    )

        producer = asyncio.ensure_future(asyncio.to_thread(produce))
        failure: str | None = None
        producer_finished = False
        try:
            failure, producer_finished = await _consume_stream_chunks(
                session=session,
                stream_key=stream_key,
                queue=queue,
                slots=slots,
                publish=publish,
                max_stream_chars=zolvane_app.max_stream_chars,
            )
        finally:
            stop.set()
            if producer_finished:
                try:
                    await producer
                except Exception:
                    logger.exception(
                        "stream producer failed for session %s", session_correlation_id(session.id)
                    )
            else:
                # The stream was cut short (buffer cap): the producer
                # thread stops at the next chunk boundary; don't block
                # the error/refresh events on it.
                producer.add_done_callback(log_producer_failure)
            session.active_streams = max(0, session.active_streams - 1)
        # The completion render is serialised with dispatches
        # (Phase 9): it rebuilds the session's tree and registries,
        # so it must not land in the middle of a dispatch's
        # handler/render section (e.g. while an async handler is
        # awaited). The lock is taken only here, at completion —
        # never while the generator runs — so a long stream does not
        # block the session's interactivity.
        if session.closed:
            # Expired/discarded while streaming (M3b): state is
            # freed and subscribers dropped; do not re-render a
            # dead session back into existence.
            return
        async with session.lock:
            try:
                zolvane_app.render(session)
            except Exception:
                logger.exception(
                    "error re-rendering after stream for session %s",
                    session_correlation_id(session.id),
                )
            session.touch()
        if failure is not None:
            # Failure must be VISIBLE (Phase 4 review fix): subscribers
            # get an `error` event with a generic message (the traceback
            # is logged server-side only, never sent). The partial
            # buffer stays in the session — it is incomplete output,
            # not a finished stream — and the session stays usable.
            # The `refresh` that follows still re-syncs the tree; the
            # frontend's error banner is not cleared by a refresh.
            state = session.stream_state(stream_key)
            publish(
                session,
                "error",
                {
                    "key": stream_key,
                    "message": failure,
                    "seq": state.seq,
                    "length": state.published_length,
                },
            )
        # Terminal refresh carries the published sequence/length, not
        # the full text or a hash (ADR 0012): the tree re-fetch it
        # triggers is the authoritative resync, seq/length let the
        # client tell whether that snapshot has caught up, and a
        # hash would false-mismatch whenever a concurrent run into
        # the same key appends before the fetch lands.
        state = session.stream_state(stream_key)
        publish(
            session,
            "refresh",
            {"key": stream_key, "seq": state.seq, "length": state.published_length},
        )

    def start_stream(session: Session, gen_fn: Callable[[], Any], stream_key: str) -> None:
        # Phase 6 concurrency cap: at most the app's
        # ``max_concurrent_streams`` generator streams run at once in
        # one session. Refusing a stream must be visible, so it uses
        # the same SSE `error` event as a failed stream (the click
        # itself still replies with the current tree as usual).
        if session.active_streams >= zolvane_app.max_concurrent_streams:
            publish(
                session,
                "error",
                {
                    "key": stream_key,
                    "message": "Too many streams are already running in this "
                    f"session (limit: {zolvane_app.max_concurrent_streams}). "
                    "Wait for one to finish and try again.",
                },
            )
            return
        session.active_streams += 1
        task = asyncio.ensure_future(run_stream(session, gen_fn, stream_key))
        stream_tasks.add(task)
        task.add_done_callback(stream_tasks.discard)
        # M3b: expiry cancels the session's stream tasks.
        session.stream_tasks.add(task)
        task.add_done_callback(session.stream_tasks.discard)

    def build_reply(
        session: Session, old_tree: dict[str, Any] | None, new_tree: dict[str, Any]
    ) -> dict[str, Any]:
        """Build the WebSocket reply for one dispatch (Phase 4 protocol).

        Protocol-1 sessions always get the frozen full-tree reply.
        Protocol-2 sessions get a patch reply when the differ produces
        one AND its JSON encoding is smaller than the tree reply's;
        otherwise they get the tree reply too.
        """
        effects = session.drain_effects()
        # M3b rotation adoption: every reply carries the session's
        # current id, so a client whose id rotated (this dispatch,
        # another tab, a tree fetch) learns the new id from the
        # next reply instead of dying with the grace window. Older
        # frontends ignore the extra field.
        if session.protocol >= 2 and old_tree is not None:
            ops = diff_trees(old_tree, new_tree)
            if ops is not None:
                patch_reply: dict[str, Any] = {
                    "type": "patch",
                    "ops": ops,
                    "effects": effects,
                    "session_id": session.id,
                }
                tree_reply: dict[str, Any] = {
                    "type": "tree",
                    "tree": new_tree,
                    "effects": effects,
                    "session_id": session.id,
                }
                if len(json.dumps(patch_reply)) < len(json.dumps(tree_reply)):
                    return patch_reply
                return tree_reply
        return {
            "type": "tree",
            "tree": new_tree,
            "effects": effects,
            "session_id": session.id,
        }

    async def create_session(request: Request) -> Response:
        # Origin policy (Phase 9): session creation is state-creating
        # HTTP, so it gets the same check as the WebSocket handshake
        # (see _origin_matches_host). A mismatched Origin is refused
        # before anything is created.
        if not _origin_matches_host(request.headers.get("origin"), request.headers.get("host", "")):
            return JSONResponse({"error": "origin does not match the host"}, status_code=403)
        try:
            payload: Any = await request.json()
        except Exception:  # empty or non-JSON body -> defaults
            payload = {}
        if not isinstance(payload, dict):
            return JSONResponse({"error": "request body must be a JSON object"}, status_code=400)
        # Auth hook (M3a): runs before path/cap checks so an
        # unauthenticated client learns nothing about pages or cap
        # state and cannot consume session slots. Rejection is a
        # generic 401; hook failure a generic 500. The returned
        # principal is bound to the session below.
        principal, auth_error = await _run_auth_hook(
            zolvane_app,
            _auth_request(
                request.method,
                request.url.path,
                request.headers,
                request.cookies,
                request.client.host if request.client is not None else None,
            ),
        )
        if auth_error == 401:
            return JSONResponse({"error": "authentication required"}, status_code=401)
        if auth_error is not None:
            return _auth_refusal(auth_error)
        path = payload.get("path", "/")
        if not isinstance(path, str) or not path.startswith("/"):
            return JSONResponse(
                {"error": "'path' must be a string starting with '/'"}, status_code=400
            )
        protocol = payload.get("protocol", 1)
        # Strictly the int 1, 2 or 3: bools are ints in Python and 2.0
        # equals 2, so both must be excluded explicitly — a float or
        # bool "protocol" is a client bug, not a negotiation.
        if isinstance(protocol, bool) or not isinstance(protocol, int) or protocol not in (1, 2, 3):
            return JSONResponse({"error": "'protocol' must be 1, 2 or 3"}, status_code=400)
        if zolvane_app.builder_for(path) is None:
            return JSONResponse({"error": f"no page registered for path {path!r}"}, status_code=404)
        # Session-creation cap (Phase 6): creation is unauthenticated,
        # so the number of live sessions is capped at the app's
        # ``max_sessions``. live_count() reaps expired sessions first,
        # so idle-expired sessions never block new ones.
        if store.live_count() >= zolvane_app.max_sessions:
            return JSONResponse(
                {
                    "error": "the server has reached its session limit "
                    f"({zolvane_app.max_sessions} live sessions); try again later"
                },
                status_code=503,
            )
        # Per-client cap (Phase 9): the global cap alone lets one
        # client hold every slot and deny everyone else until its
        # sessions expire. The client is identified by its direct
        # peer address as the server sees it — behind a reverse
        # proxy that is the proxy's address unless the server runs
        # with --proxy-headers (see docs/THREAT_MODEL.md).
        client_host = request.client.host if request.client is not None else "unknown"
        if store.live_count_for_client(client_host) >= zolvane_app.max_sessions_per_client:
            return JSONResponse(
                {
                    "error": "this client has reached its per-client session limit "
                    f"({zolvane_app.max_sessions_per_client} live sessions); "
                    "try again later"
                },
                status_code=503,
            )
        # Per-principal cap (M3a, opt-in): one authenticated
        # principal cannot hold every slot either. Only reachable
        # with an auth hook (enforced at App construction).
        if (
            zolvane_app.max_sessions_per_principal is not None
            and principal is not None
            and store.live_count_for_principal(principal) >= zolvane_app.max_sessions_per_principal
        ):
            return JSONResponse(
                {
                    "error": "this principal has reached its per-principal session limit "
                    f"({zolvane_app.max_sessions_per_principal} live sessions); "
                    "try again later"
                },
                status_code=503,
            )
        session = store.create(path, client_host=client_host, principal=principal)
        session.protocol = protocol
        try:
            tree = zolvane_app.render(session)
        except Exception:
            logger.exception("error while rendering page %r", path)
            # A failed initial render must not leave a live session
            # behind: it would hold a slot against the creation cap
            # until it idle-expired, and the client never learns its
            # id (Phase 6 review fix).
            store.discard(session.id)
            return JSONResponse(
                {"error": "internal error while rendering the page"}, status_code=500
            )
        return JSONResponse(
            {"session_id": session.id, "tree": tree, "effects": session.drain_effects()}
        )

    async def get_tree(request: Request) -> Response:
        """Return a freshly rendered tree for ``session``.

        Re-rendering (serialised with dispatches on the session lock)
        is what makes this endpoint an authoritative resync: the
        snapshot carries the current published stream text/seq, not
        whatever the last dispatch happened to render. The frontend
        uses it on reconnect and after a stream sequence gap. If the
        builder now raises, the last rendered tree is returned
        instead of failing the restore outright.
        """
        # Auth first (M3a): an unauthenticated caller gets the same
        # refusal for known and unknown ids alike. The binding
        # check needs the session, so it runs after the lookup.
        auth_request = _auth_request(
            request.method,
            request.url.path,
            request.headers,
            request.cookies,
            request.client.host if request.client is not None else None,
        )
        principal, auth_error = await _authenticate_scoped(zolvane_app, auth_request)
        if auth_error is not None:
            return _auth_refusal(auth_error)
        session = store.get(request.path_params["session_id"])
        if session is None:
            return JSONResponse({"error": "unknown session"}, status_code=404)
        if not _binding_ok(principal, session):
            return _auth_refusal(403)
        # M3b: a tree fetch is activity whose response carries the
        # current id, so it is a rotation point.
        store.rotate_if_due(session)
        async with session.lock:
            tree: dict[str, Any] | None
            try:
                tree = zolvane_app.render(session)
            except Exception:
                logger.exception(
                    "error re-rendering tree for session %s",
                    session_correlation_id(session.id),
                )
                tree = session.tree
            session.touch()
        return JSONResponse({"session_id": session.id, "tree": tree})

    async def upload_file(request: Request) -> Response:
        """Store one uploaded file in the session (Phase 4).

        Multipart form data with a ``file`` part and an ``element_id``
        field. The element's spec (recorded at render time) decides the
        size limit (413 when exceeded) and the accept list (400 when
        the file doesn't match). Size is enforced in three layers: a
        receive-level byte cap aborts the body as it arrives once it
        crosses the applicable limit (Phase 9 — this is what stops
        chunked bodies, which carry no Content-Length, from being
        consumed in full), a Content-Length pre-check rejects oversize
        bodies before they are parsed, and an exact post-read check
        backstops both. A further check enforces the per-session
        upload quota (Phase 6): if storing this file would push the
        session's total held upload bytes past the app's
        ``max_upload_bytes_per_session``, the upload is refused with
        413 (replacing a file on the same element frees its old bytes
        first). The bytes are held in the session's memory and are
        never persisted or written to a path by the framework (the
        multipart transport may transiently spool large parts to a temp
        file while parsing — Starlette behaviour); the response
        carries the file metadata that the element's tree value then
        shows.
        """
        # Origin policy (Phase 9): uploads are state-creating HTTP
        # and get the same check as session creation and the
        # WebSocket handshake (see _origin_matches_host).
        if not _origin_matches_host(request.headers.get("origin"), request.headers.get("host", "")):
            return JSONResponse({"error": "origin does not match the host"}, status_code=403)
        # Auth (M3a) before the session lookup and before any body
        # is read: an unauthenticated or wrong-principal upload is
        # refused without consuming the multipart body.
        principal, auth_error = await _authenticate_scoped(
            zolvane_app,
            _auth_request(
                request.method,
                request.url.path,
                request.headers,
                request.cookies,
                request.client.host if request.client is not None else None,
            ),
        )
        if auth_error is not None:
            return _auth_refusal(auth_error)
        session = store.get(request.path_params["session_id"])
        if session is None:
            return JSONResponse({"error": "unknown session"}, status_code=404)
        if not _binding_ok(principal, session):
            return _auth_refusal(403)
        # Size enforcement, layer 1 (Phase 4 review fix): reject an
        # oversize body BEFORE parsing it, when the request carries a
        # Content-Length header. The applicable limit is the target
        # element's max_bytes when the element is identified by the
        # `element_id` query parameter (the frontend sends it there as
        # well as in the form body); otherwise it is the largest
        # max_bytes among the session's upload elements — a body
        # bigger than that plus multipart overhead cannot succeed for
        # any element. Layer 2 is the exact post-read length check
        # further down, which also covers chunked bodies that carry no
        # Content-Length.
        limits = [
            int(spec.get("max_bytes", 5_000_000))
            for spec in session.input_specs.values()
            if spec.get("kind") == "file_upload"
        ]
        query_spec = session.input_specs.get(request.query_params.get("element_id") or "")
        if query_spec is not None and query_spec.get("kind") == "file_upload":
            limits = [int(query_spec.get("max_bytes", 5_000_000))]
        content_length = request.headers.get("content-length")
        if limits and content_length is not None:
            try:
                declared_length = int(content_length)
            except ValueError:
                declared_length = -1
            if declared_length > max(limits) + _MULTIPART_OVERHEAD_BYTES:
                return JSONResponse(
                    {
                        "error": "request body is "
                        f"{declared_length} bytes; the upload limit is "
                        f"{max(limits)} bytes"
                    },
                    status_code=413,
                )
        # Size enforcement, layer 0 (Phase 9): cap the body AS IT
        # ARRIVES. Layer 1 needs a Content-Length; a chunked body has
        # none, and without this cap the form parser would consume
        # the entire body (however large) before layer 2's exact
        # check could refuse it. The receive channel the form parser
        # consumes is wrapped with a byte counter set to the same
        # limit layer 1 uses (or, when the session has no upload
        # element to attribute the body to, the session's total
        # upload quota — no request body larger than that plus
        # framing can ever succeed here). Crossing the cap aborts
        # the parse immediately with 413; the rest of the body is
        # never read. (`request._receive` is the channel Starlette's
        # form parser reads from; the wrapper is a fresh Request over
        # the same scope so headers/query stay identical.)
        if limits:
            body_limit = max(limits) + _MULTIPART_OVERHEAD_BYTES
        else:
            body_limit = zolvane_app.max_upload_bytes_per_session + _MULTIPART_OVERHEAD_BYTES
        limited_request = Request(request.scope, _receive_with_limit(request._receive, body_limit))
        try:
            form = await limited_request.form()
        except _BodyTooLargeError:
            return JSONResponse(
                {
                    "error": "request body exceeded "
                    f"{body_limit} bytes while streaming; the upload limit is "
                    f"{max(limits) if limits else zolvane_app.max_upload_bytes_per_session} bytes"
                },
                status_code=413,
            )
        except Exception:
            return JSONResponse(
                {"error": "request body must be multipart form data"}, status_code=400
            )
        element_id = form.get("element_id")
        if not isinstance(element_id, str) or not element_id:
            return JSONResponse({"error": "'element_id' form field is required"}, status_code=400)
        spec = session.input_specs.get(element_id)
        if spec is None or spec.get("kind") != "file_upload":
            return JSONResponse(
                {"error": f"element {element_id!r} is not a file upload"}, status_code=400
            )
        upload = form.get("file")
        if not isinstance(upload, UploadFile):
            return JSONResponse({"error": "'file' form field is required"}, status_code=400)
        data = await upload.read()
        # Size enforcement, layer 2: the exact per-element check on
        # the bytes actually received (the backstop for chunked bodies
        # and for bodies the layer-1 Content-Length check could not
        # attribute to this element).
        max_bytes = int(spec.get("max_bytes", 5_000_000))
        if len(data) > max_bytes:
            return JSONResponse(
                {"error": f"file is {len(data)} bytes; the limit is {max_bytes} bytes"},
                status_code=413,
            )
        filename = upload.filename or "upload"
        content_type = upload.content_type or "application/octet-stream"
        if not _accepts_file(spec.get("accept"), filename, content_type):
            return JSONResponse(
                {"error": f"file {filename!r} does not match the accepted types"},
                status_code=400,
            )
        # Per-session upload quota (Phase 6): the per-element max_bytes
        # above bounds one file; this bounds the TOTAL bytes a session
        # holds across all its uploads, so many elements (or repeated
        # re-uploads) cannot grow session memory without limit.
        # Replacing the file on the same element frees its old bytes.
        quota = zolvane_app.max_upload_bytes_per_session
        held = sum(stored.size for stored in session.uploads.values())
        previous = session.uploads.get(element_id)
        if previous is not None:
            held -= previous.size
        if held + len(data) > quota:
            return JSONResponse(
                {
                    "error": f"this upload would exceed the session's upload "
                    f"quota of {quota} bytes ({held} bytes already stored)"
                },
                status_code=413,
            )
        session.uploads[element_id] = StoredUpload(
            name=filename, size=len(data), content_type=content_type, data=data
        )
        metadata: dict[str, Any] = {
            "name": filename,
            "size": len(data),
            "content_type": content_type,
        }
        session.inputs[element_id] = metadata
        session.touch()
        try:
            zolvane_app.render(session)
        except Exception:
            logger.exception(
                "error re-rendering after upload for session %s", session_correlation_id(session.id)
            )
            return JSONResponse({"error": "internal error after upload"}, status_code=500)
        # M3b: rotate only on success — a refused upload must not
        # strand the client with an id it never learned. The
        # response carries the current id for adoption.
        store.rotate_if_due(session)
        return JSONResponse({"ok": True, "file": metadata, "session_id": session.id})

    async def session_events(request: Request) -> Response:
        """SSE channel for one session (Phase 4 streaming).

        Unknown sessions get a plain 404 *before* any streaming starts.
        Subscribers receive ``stream`` events (protocol 3:
        sequenced deltas ``{"key", "seq", "chunk"}``; protocol 1/2:
        legacy ``{"key", "seq", "chunk", "text"}``) while a generator
        handler runs, and a ``refresh`` event when it finishes. A keep-alive comment is sent every
        ~15 seconds of silence. Keep-alives deliberately do NOT touch
        the session (Phase 6): an idle SSE connection must not keep a
        session alive forever — expiry is driven by real activity
        (events, tree fetches, uploads, stream progress) and by the
        absolute lifetime cap (M3b). When the session expires, the
        keep-alive tick ends this stream within one interval; the
        client's next tree fetch or event gets the usual
        unknown/expired-session error and it starts a fresh session.
        """
        # Auth (M3a) at connect, before the session lookup; the
        # captured request view is re-checked on every keep-alive
        # tick below, so revoked/expired credentials end the stream
        # within one keep-alive interval instead of streaming on.
        auth_request = _auth_request(
            request.method,
            request.url.path,
            request.headers,
            request.cookies,
            request.client.host if request.client is not None else None,
        )
        principal, auth_error = await _authenticate_scoped(zolvane_app, auth_request)
        if auth_error is not None:
            return _auth_refusal(auth_error)
        session = store.get(request.path_params["session_id"])
        if session is None:
            return JSONResponse({"error": "unknown session"}, status_code=404)
        if not _binding_ok(principal, session):
            return _auth_refusal(403)
        queue: asyncio.Queue[tuple[str, dict[str, Any]]] = asyncio.Queue(
            maxsize=_MAX_QUEUED_SSE_EVENTS
        )
        session.sse_queues.add(queue)
        connected_id = request.path_params["session_id"]

        async def event_stream() -> Any:
            try:
                if connected_id != session.id:
                    # Connected via a rotated-away id still in its
                    # grace window (M3b): tell the client the
                    # current id so its next reconnect uses it.
                    # Older frontends ignore the unknown event.
                    yield (f"event: session\ndata: {json.dumps({'session_id': session.id})}\n\n")
                while True:
                    try:
                        event, data = await asyncio.wait_for(
                            queue.get(), timeout=_SSE_KEEPALIVE_SECONDS
                        )
                    except asyncio.TimeoutError:
                        # asyncio.TimeoutError, not the builtin: on Python
                        # 3.10 wait_for raises the asyncio class, which was
                        # only unified with TimeoutError in 3.11. Catching
                        # the asyncio name works on every supported version
                        # (it is an alias of the builtin from 3.11 on).
                        if queue not in session.sse_queues:
                            return  # dropped as a slow consumer (Phase 9)
                        if store.get(session.id) is not session:
                            # Expired/discarded (M3b): end the stream
                            # instead of keep-aliving a dead session.
                            # The client's reconnect gets the usual
                            # unknown-session 404. Note this check
                            # does not touch the session — keep-alives
                            # are not activity.
                            return
                        if zolvane_app.auth is not None:
                            # M3a keep-alive re-check: credentials
                            # revoked/expired since connect (or a
                            # hook now failing) end the stream; the
                            # client's reconnect then gets the
                            # scoped refusal instead of more data.
                            re_principal, re_error = await _authenticate_scoped(
                                zolvane_app, auth_request
                            )
                            if re_error is not None or not _binding_ok(re_principal, session):
                                return
                        yield ": keep-alive\n\n"
                        continue
                    if queue not in session.sse_queues:
                        # Dropped by the publisher for falling too far
                        # behind (Phase 9): end the stream; the client's
                        # EventSource reconnects and re-syncs.
                        return
                    yield f"event: {event}\ndata: {json.dumps(data)}\n\n"
            finally:
                session.sse_queues.discard(queue)

        return StreamingResponse(event_stream(), media_type="text/event-stream")

    async def websocket_endpoint(websocket: WebSocket) -> None:
        session_id = websocket.path_params["session_id"]
        # Cross-site WebSocket hijacking guard (Phase 6): browsers
        # always send an Origin header on WebSocket handshakes, and a
        # page from another origin must not be able to open a socket
        # to this server with the visitor's ambient authority. If an
        # Origin is present, its host must match the Host header
        # exactly; a missing Origin means a non-browser client (CLI,
        # tests, native apps), which has no ambient-authority problem
        # and is allowed. The session id remains the real credential —
        # this check is defence in depth, not authentication.
        origin = websocket.headers.get("origin")
        if not _origin_matches_host(origin, websocket.headers.get("host", "")):
            await websocket.close(code=1008)
            return
        # Auth (M3a) on the handshake credentials, before accept:
        # rejection closes 1008 (policy), hook failure 1011
        # (internal error) — neither reveals anything about the
        # session id. The captured request view is re-checked on
        # every message below, so revoked credentials stop working
        # mid-connection, not just at the next reconnect.
        auth_request = _auth_request(
            "WEBSOCKET",
            websocket.url.path,
            websocket.headers,
            websocket.cookies,
            websocket.client.host if websocket.client is not None else None,
        )
        principal, auth_error = await _authenticate_scoped(zolvane_app, auth_request)
        if auth_error is not None:
            await websocket.close(code=1011 if auth_error == 500 else 1008)
            return
        await websocket.accept()
        session = store.get(session_id)
        if session is None:
            await websocket.send_json({"type": "error", "message": "unknown session"})
            await websocket.close(code=1008)
            return
        if not _binding_ok(principal, session):
            await websocket.send_json({"type": "error", "message": "forbidden"})
            await websocket.close(code=1008)
            return

        # Bind for the watcher/error-reply closures: ``session`` is
        # reassigned per message, this object never changes.
        bound_session = session

        async def expiry_watcher() -> None:
            """Terminate this socket when the session expires (M3b).

            Sleeps until the session's expiry deadline, polling at
            most every ``_EXPIRY_POLL_SECONDS`` because activity
            moves the idle deadline (and tests drive a fake clock).
            Idle expiry is deferred while a dispatch holds the
            session lock (``store.get`` encodes that); absolute
            expiry is not. Closing here makes the main loop's
            receive raise disconnect; the client then reconnects,
            learns the session is gone, and starts fresh. The
            watcher never touches the session — an open socket is
            not activity.
            """
            while True:
                deadline = bound_session.expiry_deadline(store.idle_timeout, store.max_lifetime)
                if deadline is None:
                    return
                remaining = deadline - store.now()
                if remaining <= 0:
                    if store.get(bound_session.id) is bound_session:
                        # Idle deadline passed mid-dispatch: deferred
                        # until the dispatch's touch lands. Recheck.
                        await asyncio.sleep(_EXPIRY_POLL_SECONDS)
                        continue
                    with contextlib.suppress(Exception):
                        await websocket.close(code=1008)
                    return
                await asyncio.sleep(min(remaining, _EXPIRY_POLL_SECONDS))

        watcher = asyncio.ensure_future(expiry_watcher())
        try:
            while True:
                raw = await websocket.receive_text()
                # Message size cap (Phase 9): one event message is
                # element ids plus a value — even a large textarea
                # commit is far below the cap — so anything bigger is
                # a broken or hostile client. It is refused before
                # parsing or storing anything: the usual error reply,
                # then a close with 1009 ("message too big"), the
                # protocol's own code for this condition.
                if len(raw.encode("utf-8")) > _MAX_WEBSOCKET_MESSAGE_BYTES:
                    await websocket.send_json(
                        {
                            "type": "error",
                            "message": "message exceeds the maximum size of "
                            f"{_MAX_WEBSOCKET_MESSAGE_BYTES} bytes",
                        }
                    )
                    await websocket.close(code=1009)
                    return
                # Re-validate the session on every message: it may have
                # expired (and been pruned) while this connection sat idle.
                # An expired session must never dispatch another event.
                live_session = store.get(session_id)
                if live_session is None:
                    await websocket.send_json({"type": "error", "message": "session expired"})
                    await websocket.close(code=1008)
                    return
                session = live_session
                # The id we connected with may be a grace alias, or
                # another tab may have rotated it (M3b): track the
                # current id so later lookups and log tags use it.
                session_id = session.id
                if zolvane_app.auth is not None:
                    # M3a per-message re-check: the hook runs again
                    # on the handshake credentials, so revocation or
                    # credential expiry takes effect on the next
                    # event, not the next reconnect. Hooks should
                    # therefore be cheap (cache inside the hook if
                    # it consults a database).
                    msg_principal, msg_error = await _authenticate_scoped(zolvane_app, auth_request)
                    if msg_error is not None or not _binding_ok(msg_principal, session):
                        await websocket.send_json(
                            {
                                "type": "error",
                                "message": "internal error" if msg_error == 500 else "forbidden",
                            }
                        )
                        await websocket.close(code=1011 if msg_error == 500 else 1008)
                        return

                # Error replies from here on carry the current
                # session id (M3b rotation adoption): binding was
                # verified for this message, so telling this client
                # the current id leaks nothing it may not hold.
                def error_reply(text: str, current: Session = bound_session) -> dict[str, Any]:
                    return {"type": "error", "message": text, "session_id": current.id}

                try:
                    data: Any = json.loads(raw)
                except json.JSONDecodeError:
                    await websocket.send_json(error_reply("message is not valid JSON"))
                    continue
                try:
                    message = validate_event_message(data)
                except ValueError as exc:
                    await websocket.send_json(error_reply(str(exc)))
                    continue
                # A validated event from the bound principal is
                # activity (M3b): touch before dispatch so a long
                # handler cannot idle-expire mid-flight, and rotate
                # the id first if it is due — the reply (tree,
                # patch or error) carries the new id.
                session.touch()
                store.rotate_if_due(session)
                session_id = session.id
                old_tree = session.tree
                try:
                    tree = await dispatch_event_async(
                        zolvane_app, session, message, start_stream=start_stream
                    )
                except DispatchError as exc:
                    await websocket.send_json(error_reply(str(exc)))
                    continue
                except Exception:
                    # Handler/builder bug: log the traceback server-side,
                    # answer generically, keep the connection alive.
                    logger.exception(
                        "error while handling event for session %s",
                        session_correlation_id(session_id),
                    )
                    await websocket.send_json(
                        error_reply("internal error while handling the event")
                    )
                    continue
                session.touch()
                try:
                    await websocket.send_json(build_reply(session, old_tree, tree))
                except RuntimeError:
                    # The expiry watcher (or the client) closed the
                    # socket while dispatching; nothing to reply to.
                    return
        except (WebSocketDisconnect, WebSocketDisconnected):
            # Client went away, or the expiry watcher closed the
            # socket under a send (M3b): either way we are done.
            return
        finally:
            watcher.cancel()

    async def spa_fallback(request: Request) -> Response:
        if dist is None:
            return HTMLResponse(_placeholder_html(zolvane_app.title))
        full_path = request.path_params.get("full_path", "")
        if full_path:
            candidate = (dist / full_path).resolve()
            if candidate.is_relative_to(dist.resolve()) and candidate.is_file():
                return FileResponse(candidate)
        # Subpath mount / root_path proxy: the shell's asset URLs
        # and the frontend's API base must carry the prefix (see
        # _mounted_index_html). Unmounted serving is unchanged.
        root_path = str(request.scope.get("root_path", "") or "")
        if root_path:
            index_html = (dist / "index.html").read_text(encoding="utf-8")
            return HTMLResponse(_mounted_index_html(index_html, root_path))
        return FileResponse(dist / "index.html")

    async def health(request: Request) -> Response:
        return JSONResponse({"status": "ok"})

    routes: list[Route | WebSocketRoute | Mount] = [
        Route("/health", health, methods=["GET"]),
        Route("/api/sessions", create_session, methods=["POST"]),
        Route("/api/sessions/{session_id}/tree", get_tree, methods=["GET"]),
        Route("/api/sessions/{session_id}/upload", upload_file, methods=["POST"]),
        Route("/api/sessions/{session_id}/events", session_events, methods=["GET"]),
        WebSocketRoute("/ws/{session_id}", websocket_endpoint),
    ]
    if dist is not None and (dist / "assets").is_dir():
        routes.append(Mount("/assets", StaticFiles(directory=dist / "assets")))
    routes.append(Route("/{full_path:path}", spa_fallback, methods=["GET"]))

    return SecurityHeadersMiddleware(Starlette(routes=routes))
