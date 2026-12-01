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
dialogs, ``key=`` element identity and light/dark theming.
"""

from zolvane.app import App, Page

__version__ = "0.1.0.dev0"

__all__ = ["App", "Page", "__version__"]
