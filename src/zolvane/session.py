"""Per-session state for Zolvane apps.

Isolation invariant: all user state lives inside :class:`Session` objects
owned by a :class:`SessionStore`. Framework code must never keep user state
in module-level or process-global mutable containers — sessions are keyed by
an opaque id and never share their state dicts, input values, UI trees or
event handlers with each other.
"""

from __future__ import annotations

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


class Session:
    """Everything the framework knows about one browser session."""

    def __init__(self, session_id: str, path: str) -> None:
        self.id = session_id
        self.path = path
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

    def create(self, path: str) -> Session:
        """Create a fresh session for ``path`` with a secure random id."""
        self.prune_expired()
        session_id = secrets.token_urlsafe(32)
        session = Session(session_id=session_id, path=path)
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

    def __len__(self) -> int:
        return len(self._sessions)
