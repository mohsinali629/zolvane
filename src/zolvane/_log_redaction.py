"""Keep session ids (bearer credentials) out of framework logs (M1b).

Session ids travel in API/WebSocket/SSE request paths
(``/api/sessions/{id}/...``, ``/ws/{id}``), so uvicorn's default
access log prints the full credential on every ID-bearing route, and
the app logger used to include the raw id in error lines. Anyone who
reads those logs owns the session until it idle-expires.

The fix has two halves, both installed by
:func:`zolvane.server.create_app` so the CLI and embedded use
(mounting inside another ASGI app) are covered alike:

* :class:`SessionIdRedactionFilter` on the ``uvicorn.access``,
  ``uvicorn.error`` and ``zolvane.server`` loggers rewrites
  id-bearing paths to ``/api/sessions/<redacted>/...`` /
  ``/ws/<redacted>``, preserving method, route shape and status.
  A logger filter composes with whatever logging configuration the
  deployer already has; replacing uvicorn's ``log_config`` wholesale
  would not, and would only cover the CLI path.
* App-logger call sites log :func:`session_correlation_id` — a short
  hash of the id — instead of the id itself, so lines about one
  session can still be correlated without carrying the credential.

Boundary: logs outside the framework's control (a reverse proxy's
access log, a hosting platform's request log) still see the raw
path. That is documented in ``docs/THREAT_MODEL.md``; this module
does not claim to fix it.
"""

from __future__ import annotations

import hashlib
import logging
import re
from typing import Any

# /api/sessions/ is a zolvane-specific prefix: redact the following
# path segment whatever it is (issued id or probe). /ws/ is generic
# enough that an embedding app might own short routes under it, so
# only redact segments long enough to be a session id (issued ids
# are 43 chars; 8 leaves generous margin while sparing /ws/chat).
_ID_PATH_RE = re.compile(r"(/api/sessions/)[^/\s\"']+|(/ws/)[A-Za-z0-9._~-]{8,}(?=[/\s\"'?#]|$)")

_REDACTED = "<redacted>"

_LOGGER_NAMES = ("uvicorn.access", "uvicorn.error", "zolvane.server")


def redact_session_ids(text: str) -> str:
    """Replace session ids in id-bearing paths with ``<redacted>``."""
    return _ID_PATH_RE.sub(lambda m: (m.group(1) or m.group(2)) + _REDACTED, text)


def session_correlation_id(session_id: str) -> str:
    """Short, non-reversible tag for correlating log lines.

    Eight hex chars of the id's SHA-256: stable for one session,
    useless as a credential.
    """
    digest = hashlib.sha256(session_id.encode("utf-8")).hexdigest()
    return f"sess:{digest[:8]}"


def _scrub(value: Any) -> Any:
    if isinstance(value, str):
        return redact_session_ids(value)
    return value


class SessionIdRedactionFilter(logging.Filter):
    """Scrub session ids from a record's message and arguments.

    Uvicorn access records carry the path in ``args``; WebSocket
    accepted/closed lines likewise. Traceback text (``exc_info``) is
    rendered by the formatter after filters run and is not scrubbed
    here — no framework exception message embeds a session id, and
    traceback frames show source lines, not values.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_session_ids(record.msg)
        args = record.args
        if isinstance(args, tuple):
            record.args = tuple(_scrub(arg) for arg in args)
        elif isinstance(args, dict):
            record.args = {key: _scrub(val) for key, val in args.items()}
        return True


def install_log_redaction() -> None:
    """Attach the redaction filter to the framework's loggers.

    Idempotent: repeated ``create_app`` calls do not stack filters.
    """
    for name in _LOGGER_NAMES:
        logger = logging.getLogger(name)
        if not any(isinstance(existing, SessionIdRedactionFilter) for existing in logger.filters):
            logger.addFilter(SessionIdRedactionFilter())
