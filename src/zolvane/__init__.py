"""Zolvane — a Python-first web UI framework.

Build beautiful interactive web apps in pure Python::

    import zolvane as ui

    app = ui.App(title="Counter")

    @app.page("/")
    def counter(page: ui.Page):
        ...

Phase 2 provides the core runtime: an ASGI server, per-session state,
a WebSocket event round-trip and the ``zolvane run`` CLI. Phase 3 adds
the design system and core component library: layout containers, the
full input set, data display, feedback (toast/progress/spinner), modal
dialogs, ``key=`` element identity and light/dark theming. Phase 4 adds
interactivity & state: an opt-in patch protocol (protocol 2), forms
with validation (``zolvane.validators``), file upload, SSE streaming
with generator handlers, tabs/sidebar, a sortable/paginated dataframe
and built-in charts. Phase 5 adds packaging (the wheel bundles the
frontend) and deployment support. Phase 6 adds hardening: resource
caps on ``App`` (``max_sessions``, ``max_upload_bytes_per_session``,
``max_stream_chars``, ``max_concurrent_streams``), security headers
with a Content-Security-Policy, a WebSocket origin check, and
accessibility fixes (modal focus trap, assertive error toasts, WCAG
token contrast) — see docs/THREAT_MODEL.md and ADR 0009.
"""

from zolvane import validators
from zolvane.app import App, AuthRequest, Design, Page
from zolvane.session import UploadedFile

__version__ = "0.1.0b11"

__all__ = ["App", "AuthRequest", "Design", "Page", "UploadedFile", "__version__", "validators"]
