"""Per-session state for Zolvane apps.

Isolation invariant: all user state lives inside :class:`Session` objects
owned by a :class:`SessionStore`. Framework code must never keep user state
in module-level or process-global mutable containers — sessions are keyed by
an opaque id and never share their state dicts, input values, UI trees or
event handlers with each other.
"""

from __future__ import annotations

import asyncio
import secrets
import time
from collections.abc import Callable
from typing import Any

# An event handler is a zero-argument callable registered for one element in
# one session. Handlers are stored server-side only; they are never
# serialised into the UI tree sent to the browser.
EventHandler = Callable[[], None]

# Default idle timeout after which a session is expired and dropped.
DEFAULT_TTL_SECONDS = 30 * 60.0


class UploadedFile:
    """A file uploaded by one session's browser (Phase 4).

    The bytes are held **in session memory**, owned by the session:
    the framework never persists them or writes them to a path, and
    they are dropped when the session expires. (Transport caveat: the
    multipart parser — Starlette's — may transiently spool a large
    part, over roughly 1 MB, to a temp file while the request is being
    parsed; that spool file is the parser's, not framework storage.)
    Returned by ``page.file_upload(...)``.

    ``name`` is **attacker-controlled metadata** supplied by the
    client: treat it as untrusted input, and never use it as a
    filesystem path without sanitising it first.
    """

    def __init__(self, name: str, size: int, content_type: str, data: bytes) -> None:
        self.name = name
        self.size = size
        self.content_type = content_type
        self._data = data

    def read(self) -> bytes:
        """Return the file's raw bytes."""
        return self._data

    def text(self, encoding: str = "utf-8") -> str:
        """Decode the file's bytes as text (UTF-8 by default)."""
        return self._data.decode(encoding)

    def __repr__(self) -> str:
        return (
            f"UploadedFile(name={self.name!r}, size={self.size}, "
            f"content_type={self.content_type!r})"
        )


class Session:
    """Everything the framework knows about one browser session."""

    def __init__(self, session_id: str, path: str, *, client_host: str | None = None) -> None:
        self.id = session_id
        self.path = path
        # The direct peer address that created this session, as the
        # server saw it (Phase 9) — the identity the per-client
        # session limit counts by. ``None`` for sessions created
        # without a request context (tests, tools); those are not
        # counted against any client's limit.
        self.client_host = client_host
        # User state, exposed to page builders as ``page.state``.
        self.state: dict[str, Any] = {}
        # Current values of input elements, keyed by element id. Values are
        # stored in their coerced Python types (str for text-like inputs,
        # int/float for number/slider, bool for checkbox) — the wire format
        # is always a string; the server coerces on receipt (see
        # ``zolvane.server``).
        self.inputs: dict[str, Any] = {}
        # Element id -> input spec (kind, options, range), rebuilt on every
        # render; the server uses it to validate/coerce change events.
        self.input_specs: dict[str, dict[str, Any]] = {}
        # Modal id -> open flag. Modal visibility is framework state, kept
        # out of the user's ``page.state`` dict.
        self.modals: dict[str, bool] = {}
        # One-shot effects (e.g. toasts) queued for the next tree reply.
        # Drained by the server into the reply that ends the current
        # dispatch (or the session-creation reply); never persisted.
        self.effects: list[dict[str, Any]] = []
        # The most recently rendered UI tree (JSON-serialisable).
        self.tree: dict[str, Any] | None = None
        # Element id -> {event name -> handler}, rebuilt on every render.
        self.handlers: dict[str, dict[str, EventHandler]] = {}
        # Element id -> element type, for interactive elements only.
        self.elements: dict[str, str] = {}
        # Wire protocol negotiated at session creation (Phase 4): 1 =
        # full-tree replies, 2 = patch replies when smaller (see
        # zolvane.differ). Protocol 1 is the default and the frozen v1
        # behaviour.
        self.protocol: int = 1
        # Stream key -> accumulated streamed text (Phase 4). Buffers live
        # server-side so a stream_output element shows the full text in
        # every render and after a reconnect.
        self.streams: dict[str, str] = {}
        # File-upload element id -> the uploaded file (Phase 4). Bytes
        # are held in session memory (never persisted by the framework)
        # and dropped with the session.
        self.uploads: dict[str, UploadedFile] = {}
        # Form-validation gating (Phase 4 review fix): a field's
        # validator runs on `change` only once the field has been
        # validated before — i.e. it has an error state, or its form
        # has had a submit attempt. `validated_fields` holds the input
        # ids a submit attempt has validated; `submitted_forms` holds
        # the form ids that have seen at least one submit attempt.
        self.validated_fields: set[str] = set()
        self.submitted_forms: set[str] = set()
        # Input element id -> current form-validation error message.
        # Set by submit/change validation; attached to the node's props
        # as "error" at render time.
        self.form_errors: dict[str, str] = {}
        # Framework widget state keyed by namespaced element-derived
        # keys (tabs: active index; dataframe: sort/page). Deliberately
        # separate from the user's ``page.state`` dict.
        self.ui_state: dict[str, Any] = {}
        # Form element id -> {"fields": [input ids], "on_submit":
        # handler}, rebuilt on every render (Phase 4 forms).
        self.forms: dict[str, dict[str, Any]] = {}
        # Submit-button element id -> its form's element id.
        self.submit_forms: dict[str, str] = {}
        # Button element id -> stream key, for generator handlers
        # registered with stream_into= (Phase 4 streaming).
        self.stream_targets: dict[str, str] = {}
        # Live SSE subscriber queues for this session (Phase 4). Each
        # queue receives (event_name, data) pairs from the server's
        # publish helper while its /events connection is open.
        self.sse_queues: set[asyncio.Queue[tuple[str, dict[str, Any]]]] = set()
        # Number of generator streams currently running for this
        # session (Phase 6): the server increments it when a stream
        # starts and decrements it when the stream's task ends, and
        # refuses to start more than the app's
        # ``max_concurrent_streams`` at once.
        self.active_streams: int = 0
        # Per-session dispatch serialisation (Phase 9): the server
        # holds this lock around one whole event dispatch and around
        # a stream's completion render, so two dispatches — from two
        # WebSocket connections sharing this session id, or a
        # dispatch racing a stream completion — can never interleave
        # their handler/render sections. An ``await`` inside an async
        # handler is a genuine interleaving window on the event loop;
        # without the lock, a second dispatch could run against
        # half-mutated state and its render could then be overwritten
        # by the first dispatch's. The lock is deliberately NOT held
        # while a stream generator runs (only around its completion
        # render), so a long stream never freezes the session. The
        # lock belongs to one loop at a time: the synchronous
        # ``dispatch_event`` wrapper cannot wait on it from another
        # thread's loop, so it fails fast when the lock is already
        # held rather than hanging (see server.dispatch_event).
        self.lock = asyncio.Lock()
        now = time.monotonic()
        self.created_at = now
        self.last_seen = now

    def touch(self) -> None:
        """Mark the session as active (resets the idle-expiry clock)."""
        self.last_seen = time.monotonic()

    def drain_effects(self) -> list[dict[str, Any]]:
        """Return the queued one-shot effects and clear the queue.

        Each queued effect is delivered exactly once: in the reply that
        drains it. Effects queued during a render that is superseded
        (e.g. the intermediate render of a change dispatch) stay queued
        and are delivered with the final reply of that dispatch.
        """
        effects = self.effects
        self.effects = []
        return effects

    def is_expired(self, ttl_seconds: float, now: float | None = None) -> bool:
        current = time.monotonic() if now is None else now
        return current - self.last_seen > ttl_seconds


class SessionStore:
    """Creates, looks up and expires :class:`Session` objects.

    Sessions live in process memory only: the default deployment is a
    single worker process (see docs/ARCHITECTURE.md).
    """

    def __init__(self, ttl_seconds: float = DEFAULT_TTL_SECONDS) -> None:
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")
        self._ttl_seconds = ttl_seconds
        self._sessions: dict[str, Session] = {}

    def create(self, path: str, *, client_host: str | None = None) -> Session:
        """Create a fresh session for ``path`` with a secure random id."""
        self.prune_expired()
        session_id = secrets.token_urlsafe(32)
        session = Session(session_id=session_id, path=path, client_host=client_host)
        self._sessions[session_id] = session
        return session

    def get(self, session_id: str) -> Session | None:
        """Return the live session for ``session_id``, or ``None``.

        Unknown ids and expired sessions both return ``None``; an expired
        session is removed from the store as a side effect.
        """
        session = self._sessions.get(session_id)
        if session is None:
            return None
        if session.is_expired(self._ttl_seconds):
            del self._sessions[session_id]
            return None
        return session

    def discard(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)

    def prune_expired(self) -> int:
        """Drop every expired session; returns how many were removed."""
        expired = [
            session_id
            for session_id, session in self._sessions.items()
            if session.is_expired(self._ttl_seconds)
        ]
        for session_id in expired:
            del self._sessions[session_id]
        return len(expired)

    def live_count(self) -> int:
        """The number of live sessions, after reaping expired ones.

        Used by the server to enforce the app's ``max_sessions`` cap
        (Phase 6): expired sessions never count against the cap.
        """
        self.prune_expired()
        return len(self._sessions)

    def live_count_for_client(self, client_host: str) -> int:
        """The number of live sessions created by one client (Phase 9).

        Used by the server to enforce the app's
        ``max_sessions_per_client`` cap, so a single client cannot
        hold every slot of the global cap. Expired sessions are
        reaped before counting, exactly as in :meth:`live_count`.
        """
        self.prune_expired()
        return sum(1 for s in self._sessions.values() if s.client_host == client_host)

    def __len__(self) -> int:
        return len(self._sessions)
