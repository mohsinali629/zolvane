"""M1b log redaction: session ids never reach framework logs.

Unit level: the path scrubber, the correlation tag, the logging
filter, and idempotent installation. The real-CLI subprocess proof
lives in tests/e2e/test_log_redaction_e2e.py.
"""

import logging

from zolvane._log_redaction import (
    SessionIdRedactionFilter,
    install_log_redaction,
    redact_session_ids,
    session_correlation_id,
)

SYNTHETIC_ID = "synthetic-test-session-id-0001"


def test_redacts_api_session_paths() -> None:
    line = f'127.0.0.1 - "GET /api/sessions/{SYNTHETIC_ID}/tree HTTP/1.1" 200'
    assert redact_session_ids(line) == (
        '127.0.0.1 - "GET /api/sessions/<redacted>/tree HTTP/1.1" 200'
    )


def test_redacts_websocket_paths() -> None:
    line = f'127.0.0.1 - "WebSocket /ws/{SYNTHETIC_ID}" [accepted]'
    assert redact_session_ids(line) == ('127.0.0.1 - "WebSocket /ws/<redacted>" [accepted]')


def test_redacts_websocket_paths_with_query_or_fragment() -> None:
    # Regression (reviewer finding): a query string or fragment after
    # the id must not defeat the /ws/ pattern.
    for suffix in ("?x=1", "#frag", "?token=abc&y=2"):
        line = f'127.0.0.1 - "WebSocket /ws/{SYNTHETIC_ID}{suffix}" [accepted]'
        redacted = redact_session_ids(line)
        assert SYNTHETIC_ID not in redacted
        assert f"/ws/<redacted>{suffix}" in redacted


def test_redacts_probe_ids_on_api_prefix() -> None:
    # /api/sessions/ is zolvane-specific: even a short probe segment
    # is redacted, issued id or not.
    assert redact_session_ids("GET /api/sessions/nope/tree") == (
        "GET /api/sessions/<redacted>/tree"
    )


def test_leaves_short_foreign_ws_routes_alone() -> None:
    # An embedding app may own /ws/chat; only id-length segments go.
    assert redact_session_ids('"WebSocket /ws/chat" [accepted]') == (
        '"WebSocket /ws/chat" [accepted]'
    )


def test_leaves_unrelated_text_alone() -> None:
    line = '127.0.0.1 - "GET /health HTTP/1.1" 200'
    assert redact_session_ids(line) == line


def test_correlation_id_is_stable_and_not_the_credential() -> None:
    tag = session_correlation_id(SYNTHETIC_ID)
    assert tag == session_correlation_id(SYNTHETIC_ID)
    assert tag.startswith("sess:")
    assert SYNTHETIC_ID not in tag
    assert tag != session_correlation_id("another-synthetic-id-0002")


def _record(msg: object, args: object) -> logging.LogRecord:
    return logging.LogRecord(
        name="uvicorn.access",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=msg,  # type: ignore[arg-type]
        args=args,  # type: ignore[arg-type]
        exc_info=None,
    )


def test_filter_scrubs_uvicorn_access_args() -> None:
    # Uvicorn access records carry (client, method, path, version, status).
    record = _record(
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1234", "GET", f"/api/sessions/{SYNTHETIC_ID}/events", "1.1", 200),
    )
    assert SessionIdRedactionFilter().filter(record) is True
    assert SYNTHETIC_ID not in record.getMessage()
    assert "/api/sessions/<redacted>/events" in record.getMessage()
    assert "200" in record.getMessage()


def test_filter_scrubs_message_and_dict_args() -> None:
    record = _record(f"connect /ws/{SYNTHETIC_ID} via %(path)s", ({"path": f"/ws/{SYNTHETIC_ID}"},))
    assert SessionIdRedactionFilter().filter(record) is True
    assert SYNTHETIC_ID not in record.getMessage()


def test_install_is_idempotent() -> None:
    install_log_redaction()
    install_log_redaction()
    for name in ("uvicorn.access", "uvicorn.error", "zolvane.server"):
        filters = [
            f for f in logging.getLogger(name).filters if isinstance(f, SessionIdRedactionFilter)
        ]
        assert len(filters) == 1, name
