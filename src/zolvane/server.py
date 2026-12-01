"""HTTP/WebSocket server for a Zolvane :class:`~zolvane.app.App`.

Wire protocol (Phase 2, as built):

* ``POST /api/sessions`` with JSON body ``{"path": "/"}`` creates a session,
  runs the page builder, and replies ``{"session_id": ..., "tree": ...}``.
* ``GET /api/sessions/{session_id}/tree`` returns the session's current
  tree (used by the frontend to restore state after a reconnect).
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

There is no ``eval``/``exec`` of client data anywhere: incoming messages
are parsed as JSON and validated field by field before dispatch.
"""

from __future__ import annotations

import html
import json
import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect

from zolvane.app import App
from zolvane.session import Session, SessionStore

logger = logging.getLogger("zolvane.server")

_EVENT_KINDS = ("click", "change", "close")

# Element types that accept "change" events.
_INPUT_TYPES = frozenset({"text_input", "textarea", "number_input", "select", "checkbox", "slider"})


class DispatchError(Exception):
    """A client-visible dispatch problem (unknown element, wrong event...)."""


@dataclass(frozen=True)
class EventMessage:
    """A validated client event message."""

    element_id: str
    event: str
    value: str | None = None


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
        raise ValueError("'event' must be 'click', 'change' or 'close'")
    value = data.get("value")
    if value is not None and not isinstance(value, str):
        raise ValueError("'value' must be a string")
    if event == "change" and value is None:
        raise ValueError("'change' events must carry a string 'value'")
    return EventMessage(element_id=element_id, event=event, value=value)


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
    if element_type == "checkbox":
        if raw == "true":
            return True
        if raw == "false":
            return False
        raise DispatchError(
            f"element {message.element_id!r} expects 'true' or 'false', got {raw!r}"
        )
    if element_type == "select":
        options = spec.get("options", [])
        if raw not in options:
            raise DispatchError(f"value {raw!r} is not an option of element {message.element_id!r}")
        return raw
    raise DispatchError(f"element {message.element_id!r} does not accept 'change' events")


def dispatch_event(app: App, session: Session, message: EventMessage) -> dict[str, Any]:
    """Run one validated event against ``session`` and return the new tree.

    Raises :class:`DispatchError` for client-visible problems. Exceptions
    raised by user handlers or builders propagate to the caller, which logs
    them and answers with a generic error.
    """
    element_type = session.elements.get(message.element_id)
    if element_type is None:
        raise DispatchError(f"unknown element {message.element_id!r}")

    if message.event == "change":
        if element_type not in _INPUT_TYPES:
            raise DispatchError(f"element {message.element_id!r} does not accept 'change' events")
        if session.input_specs.get(message.element_id, {}).get("disabled"):
            # Disabled inputs are enforced server-side, not just rendered
            # disabled: a crafted client must not be able to write to one.
            raise DispatchError(f"element {message.element_id!r} is disabled")
        coerced = coerce_change_value(session, message, element_type)
        # 1. Store the new (coerced) value, 2. re-render so the handler
        # registry is rebuilt with closures that see the new value, 3. run
        # on_change if the fresh registry has one, 4. re-render and return
        # the tree.
        session.inputs[message.element_id] = coerced
        app.render(session)
        handler = session.handlers.get(message.element_id, {}).get("change")
        if handler is not None:
            handler()
        return app.render(session)

    # "click" and "close" both dispatch to a registered zero-arg handler.
    handler = session.handlers.get(message.element_id, {}).get(message.event)
    if handler is None:
        raise DispatchError(
            f"element {message.element_id!r} does not accept {message.event!r} events"
        )
    handler()
    return app.render(session)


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


def create_app(
    zolvane_app: App,
    *,
    session_store: SessionStore | None = None,
    frontend_dist: Path | None = None,
) -> Starlette:
    """Build the Starlette ASGI app serving ``zolvane_app``."""
    store = session_store if session_store is not None else SessionStore()
    dist = frontend_dist if frontend_dist is not None else _discover_frontend_dist()

    async def create_session(request: Request) -> Response:
        try:
            payload: Any = await request.json()
        except Exception:  # empty or non-JSON body -> defaults
            payload = {}
        if not isinstance(payload, dict):
            return JSONResponse({"error": "request body must be a JSON object"}, status_code=400)
        path = payload.get("path", "/")
        if not isinstance(path, str) or not path.startswith("/"):
            return JSONResponse(
                {"error": "'path' must be a string starting with '/'"}, status_code=400
            )
        if zolvane_app.builder_for(path) is None:
            return JSONResponse({"error": f"no page registered for path {path!r}"}, status_code=404)
        session = store.create(path)
        try:
            tree = zolvane_app.render(session)
        except Exception:
            logger.exception("error while rendering page %r", path)
            return JSONResponse(
                {"error": "internal error while rendering the page"}, status_code=500
            )
        return JSONResponse(
            {"session_id": session.id, "tree": tree, "effects": session.drain_effects()}
        )

    async def get_tree(request: Request) -> Response:
        session = store.get(request.path_params["session_id"])
        if session is None:
            return JSONResponse({"error": "unknown session"}, status_code=404)
        session.touch()
        return JSONResponse({"session_id": session.id, "tree": session.tree})

    async def websocket_endpoint(websocket: WebSocket) -> None:
        session_id = websocket.path_params["session_id"]
        await websocket.accept()
        session = store.get(session_id)
        if session is None:
            await websocket.send_json({"type": "error", "message": "unknown session"})
            await websocket.close(code=1008)
            return
        try:
            while True:
                raw = await websocket.receive_text()
                # Re-validate the session on every message: it may have
                # expired (and been pruned) while this connection sat idle.
                # An expired session must never dispatch another event.
                live_session = store.get(session_id)
                if live_session is None:
                    await websocket.send_json({"type": "error", "message": "session expired"})
                    await websocket.close(code=1008)
                    return
                session = live_session
                try:
                    data: Any = json.loads(raw)
                except json.JSONDecodeError:
                    await websocket.send_json(
                        {"type": "error", "message": "message is not valid JSON"}
                    )
                    continue
                try:
                    message = validate_event_message(data)
                except ValueError as exc:
                    await websocket.send_json({"type": "error", "message": str(exc)})
                    continue
                try:
                    tree = dispatch_event(zolvane_app, session, message)
                except DispatchError as exc:
                    await websocket.send_json({"type": "error", "message": str(exc)})
                    continue
                except Exception:
                    # Handler/builder bug: log the traceback server-side,
                    # answer generically, keep the connection alive.
                    logger.exception("error while handling event for session %s", session_id)
                    await websocket.send_json(
                        {
                            "type": "error",
                            "message": "internal error while handling the event",
                        }
                    )
                    continue
                session.touch()
                await websocket.send_json(
                    {"type": "tree", "tree": tree, "effects": session.drain_effects()}
                )
        except WebSocketDisconnect:
            return

    async def spa_fallback(request: Request) -> Response:
        if dist is None:
            return HTMLResponse(_placeholder_html(zolvane_app.title))
        full_path = request.path_params.get("full_path", "")
        if full_path:
            candidate = (dist / full_path).resolve()
            if candidate.is_relative_to(dist.resolve()) and candidate.is_file():
                return FileResponse(candidate)
        return FileResponse(dist / "index.html")

    routes: list[Route | WebSocketRoute | Mount] = [
        Route("/api/sessions", create_session, methods=["POST"]),
        Route("/api/sessions/{session_id}/tree", get_tree, methods=["GET"]),
        WebSocketRoute("/ws/{session_id}", websocket_endpoint),
    ]
    if dist is not None and (dist / "assets").is_dir():
        routes.append(Mount("/assets", StaticFiles(directory=dist / "assets")))
    routes.append(Route("/{full_path:path}", spa_fallback, methods=["GET"]))

    return Starlette(routes=routes)
