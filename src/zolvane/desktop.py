"""Desktop mode: run a Zolvane app in a native window (ADR 0016).

``app.run_desktop()`` (or ``zolvane desktop app.py``) serves the app
on ``127.0.0.1`` at an ephemeral port and shows it in a pywebview
window — WebView2 on Windows, WKWebView on macOS, GTK/WebKit or Qt
on Linux. pywebview is an **optional extra** (``zolvane[desktop]``),
imported lazily here and nowhere else: the core install is unchanged
and importing :mod:`zolvane` never touches it.

Loopback is not private by itself: any local process, another user
on a shared machine, or a web page attempting DNS rebinding could
otherwise reach the port and drive the app with the desktop user's
authority. So the server sits behind a per-launch gate:

* the window's first navigation carries a one-time launch token
  (``secrets.token_urlsafe(32)``) to a reserved exchange path;
* the gate answers with a redirect and an ``HttpOnly``,
  ``SameSite=Strict`` cookie holding a *separate* per-launch secret,
  and the launch token is dead from that moment (replaying the URL
  gains nothing);
* every later HTTP/WebSocket request must present that cookie
  (constant-time comparison) and a ``Host`` header naming exactly
  this launch's ``127.0.0.1:<port>`` — everything else gets a
  generic 403 / WebSocket close before the app sees it.

The gate composes with ``App(auth=...)`` rather than replacing it:
the gate decides *which client* may talk to this launch at all, the
auth hook still decides *which principal* a session belongs to.
Residual risk, honestly: a process running as the same OS user can
in principle read the cookie out of the webview's store or the
secret out of this process's memory — the gate stops other users,
sandboxed apps and browsers, not same-user malware. See ADR 0016.

Shutdown: ``webview.start()`` blocks until the window closes; the
server thread is then told to exit and joined, so closing the
window leaves no orphan server. The window-closed event also flags
shutdown as a belt-and-braces path if ``start()`` ever returns late.
"""

from __future__ import annotations

import hmac
import secrets
import socket
import threading
import time
from http.cookies import SimpleCookie
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, quote

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, MutableMapping

    from zolvane.app import App

    Scope = MutableMapping[str, Any]
    Message = MutableMapping[str, Any]
    Receive = Callable[[], Awaitable[Message]]
    Send = Callable[[Message], Awaitable[None]]
    ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

# Reserved exchange path: deliberately unlike any app page path, and
# intercepted by the gate before routing, so it can never collide
# with (or be shadowed by) an app route.
_LAUNCH_PATH = "/__zolvane_desktop__/launch"
_COOKIE_NAME = "zolvane_desktop"
_HOST = "127.0.0.1"
_START_TIMEOUT_SECONDS = 10.0
_SHUTDOWN_TIMEOUT_SECONDS = 5.0


class DesktopError(RuntimeError):
    """Desktop mode cannot start (missing extra, server failure)."""


def _load_webview() -> Any:
    """Import pywebview, or raise with the install instruction."""
    try:
        # importlib, not a plain import: pywebview is an optional
        # extra with no stubs, and the core type check must not
        # depend on it being installed.
        import importlib

        webview = importlib.import_module("webview")
    except ImportError as exc:
        raise DesktopError(
            "desktop mode requires pywebview, which is not installed. "
            "Install the optional extra:  pip install 'zolvane[desktop]'  "
            "(on Linux you also need the system GTK/WebKit or Qt libraries "
            "pywebview binds to — see docs/GUIDE.md, 'Desktop apps')"
        ) from exc
    return webview


class _DesktopGate:
    """ASGI gate enforcing the per-launch secret (see module docstring)."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        port: int,
        launch_token: str,
        cookie_secret: str,
        redirect_path: str,
    ) -> None:
        self._app = app
        self._expected_host = f"{_HOST}:{port}"
        self._launch_token = launch_token
        self._cookie_secret = cookie_secret
        self._redirect_path = redirect_path
        self._launch_used = False
        self._lock = threading.Lock()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self._app(scope, receive, send)
            return
        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope.get("headers", [])
        }
        if headers.get("host", "") != self._expected_host:
            await self._refuse(scope, send)
            return
        if self._cookie_ok(headers.get("cookie", "")):
            await self._app(scope, receive, send)
            return
        if (
            scope["type"] == "http"
            and scope.get("method") == "GET"
            and scope.get("path") == _LAUNCH_PATH
            and self._redeem_launch_token(scope.get("query_string", b"").decode("latin-1"))
        ):
            await self._exchange(send)
            return
        await self._refuse(scope, send)

    def _cookie_ok(self, cookie_header: str) -> bool:
        jar = SimpleCookie()
        try:
            jar.load(cookie_header)
        except Exception:
            return False
        morsel = jar.get(_COOKIE_NAME)
        if morsel is None:
            return False
        return hmac.compare_digest(
            morsel.value.encode("utf-8", "surrogatepass"),
            self._cookie_secret.encode("ascii"),
        )

    def _redeem_launch_token(self, query_string: str) -> bool:
        """Consume the one-time launch token; True only for its first use."""
        presented = parse_qs(query_string).get("token", [""])[0]
        with self._lock:
            if self._launch_used:
                return False
            if not hmac.compare_digest(
                presented.encode("utf-8", "surrogatepass"),
                self._launch_token.encode("ascii"),
            ):
                return False
            self._launch_used = True
            return True

    async def _exchange(self, send: Send) -> None:
        cookie = f"{_COOKIE_NAME}={self._cookie_secret}; Path=/; HttpOnly; SameSite=Strict"
        await send(
            {
                "type": "http.response.start",
                "status": 303,
                "headers": [
                    (b"location", self._redirect_path.encode("latin-1")),
                    (b"set-cookie", cookie.encode("latin-1")),
                    (b"content-length", b"0"),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": b""})

    async def _refuse(self, scope: Scope, send: Send) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        body = b"forbidden"
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [
                    (b"content-type", b"text/plain; charset=utf-8"),
                    (b"content-length", str(len(body)).encode("latin-1")),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


def _validate_dimension(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive int: {value!r}")
    return value


def run_desktop(
    app: App,
    *,
    title: str | None = None,
    width: int = 1100,
    height: int = 760,
    path: str = "/",
    debug: bool = False,
    _webview: Any = None,
) -> None:
    """Serve ``app`` on loopback and show it in a desktop window.

    Blocks until the window is closed, then shuts the server down.
    ``title`` defaults to the app's title; ``path`` is the page the
    window opens on. ``debug=True`` enables pywebview's developer
    tools. Requires the ``zolvane[desktop]`` extra; without it this
    raises :class:`DesktopError` with the install command, before
    anything is started.

    ``_webview`` is a test seam: a fake pywebview module. Production
    code never passes it.
    """
    width = _validate_dimension("width", width)
    height = _validate_dimension("height", height)
    if not path.startswith("/"):
        raise ValueError(f"path must start with '/': {path!r}")
    webview = _webview if _webview is not None else _load_webview()

    # Bind first, serve second: the OS picks the ephemeral port, so
    # there is no probe-then-bind race and the gate knows the exact
    # Host authority before the first request can arrive. Loopback
    # only — never 0.0.0.0, whatever the app does in web mode.
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((_HOST, 0))
        sock.listen(128)
    except OSError as exc:
        sock.close()
        raise DesktopError(f"could not bind a loopback port for desktop mode: {exc}") from exc
    port = sock.getsockname()[1]

    from zolvane.server import create_app

    launch_token = secrets.token_urlsafe(32)
    gate = _DesktopGate(
        create_app(app),
        port=port,
        launch_token=launch_token,
        cookie_secret=secrets.token_urlsafe(32),
        redirect_path=path,
    )

    import uvicorn

    # access_log off: the launch URL carries the one-time token, and
    # it must not land in a log file even though it is single-use.
    config = uvicorn.Config(gate, host=_HOST, port=port, access_log=False, log_level="warning")
    server = uvicorn.Server(config)
    server_error: list[BaseException] = []

    def _serve() -> None:
        try:
            server.run(sockets=[sock])
        except BaseException as exc:  # surfaced on the main thread below
            server_error.append(exc)

    thread = threading.Thread(target=_serve, name="zolvane-desktop-server", daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + _START_TIMEOUT_SECONDS
        while not server.started:
            if server_error:
                raise DesktopError(f"desktop server failed to start: {server_error[0]}")
            if not thread.is_alive():
                raise DesktopError("desktop server exited during startup")
            if time.monotonic() > deadline:
                raise DesktopError("desktop server did not start in time")
            time.sleep(0.02)

        launch_url = f"http://{_HOST}:{port}{_LAUNCH_PATH}?token={quote(launch_token)}"
        window = webview.create_window(
            title if title is not None else app.title,
            launch_url,
            width=width,
            height=height,
        )
        # Belt and braces: start() returning is the normal shutdown
        # path, but flagging exit on the closed event means the
        # server stops even if a backend's start() lingers.
        events = getattr(window, "events", None)
        closed = getattr(events, "closed", None)
        if closed is not None:
            closed += lambda: setattr(server, "should_exit", True)
        webview.start(debug=debug)
    finally:
        server.should_exit = True
        thread.join(timeout=_SHUTDOWN_TIMEOUT_SECONDS)
        if thread.is_alive():
            server.force_exit = True
            thread.join(timeout=_SHUTDOWN_TIMEOUT_SECONDS)
        sock.close()
