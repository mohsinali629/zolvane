"""Desktop mode tests (ADR 0016): fake pywebview, real loopback server.

No GUI exists in CI, so window creation is faked through the
``_webview`` seam while everything else is real: the ephemeral
loopback bind, the per-launch secret gate, session creation, the
WebSocket handshake and shutdown on window close.
"""

from __future__ import annotations

import socket
import sys
import threading
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlsplit

import httpx2 as httpx
import pytest

import zolvane as ui
from zolvane import cli
from zolvane.desktop import DesktopError, run_desktop


class FakeEvent:
    def __init__(self) -> None:
        self.handlers: list[Callable[[], Any]] = []

    def __iadd__(self, handler: Callable[[], Any]) -> FakeEvent:
        self.handlers.append(handler)
        return self

    def fire(self) -> None:
        for handler in self.handlers:
            handler()


class FakeWebview:
    """Stands in for the pywebview module.

    ``on_start`` runs inside ``start()`` — the window is "open" and
    the server is live — then the closed event fires and ``start``
    returns, exactly like a user closing the window.
    """

    def __init__(self, on_start: Callable[[str], None] | None = None) -> None:
        self.on_start = on_start
        self.window: SimpleNamespace | None = None
        self.create_args: tuple[Any, ...] = ()
        self.create_kwargs: dict[str, Any] = {}
        self.start_kwargs: dict[str, Any] = {}

    def create_window(self, *args: Any, **kwargs: Any) -> SimpleNamespace:
        self.create_args = args
        self.create_kwargs = kwargs
        self.window = SimpleNamespace(events=SimpleNamespace(closed=FakeEvent()))
        return self.window

    def start(self, **kwargs: Any) -> None:
        self.start_kwargs = kwargs
        assert self.window is not None
        if self.on_start is not None:
            self.on_start(self.create_args[1])
        self.window.events.closed.fire()


def make_app(**kwargs: Any) -> ui.App:
    app = ui.App(title="Desktop Counter", **kwargs)

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.heading("Counter")
        page.text(f"Count: {page.state.get('count', 0)}")

    return app


def exchange(http: httpx.Client, launch_url: str) -> str:
    """Redeem the launch token; return the gate Cookie header value."""
    parts = urlsplit(launch_url)
    response = http.get(f"{parts.path}?{parts.query}")
    assert response.status_code == 303
    set_cookie = response.headers["set-cookie"]
    assert "HttpOnly" in set_cookie
    assert "SameSite=Strict" in set_cookie
    return set_cookie.split(";", 1)[0]


def test_missing_extra_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    # A None entry in sys.modules makes `import webview` raise
    # ImportError, simulating an install without the extra.
    monkeypatch.setitem(sys.modules, "webview", None)
    with pytest.raises(DesktopError, match=r"zolvane\[desktop\]"):
        run_desktop(make_app())


@pytest.mark.parametrize(
    "kwargs",
    [{"width": 0}, {"height": -1}, {"width": True}, {"path": "no-slash"}],
)
def test_invalid_arguments_refused_before_starting(kwargs: dict[str, Any]) -> None:
    fake = FakeWebview()
    with pytest.raises(ValueError):
        run_desktop(make_app(), _webview=fake, **kwargs)
    assert fake.window is None


def test_window_gets_loopback_launch_url_and_gate_enforces_secret() -> None:
    seen: dict[str, Any] = {}

    def on_start(launch_url: str) -> None:
        parts = urlsplit(launch_url)
        seen["parts"] = parts
        base = f"http://{parts.netloc}"
        with httpx.Client(base_url=base, trust_env=False, timeout=10) as http:
            # No cookie: everything is refused, health included.
            assert http.get("/").status_code == 403
            assert http.get("/health").status_code == 403
            assert http.post("/api/sessions", json={"path": "/"}).status_code == 403
            # A guessed token does not redeem.
            assert http.get("/__zolvane_desktop__/launch?token=guess").status_code == 403
            cookie = exchange(http, launch_url)
            seen["cookie"] = cookie
            # Drop the jar copy so the replay below is a genuinely
            # unauthenticated request carrying only the spent token.
            http.cookies.clear()
            # The launch token is one-time: replaying it is refused
            # even though it was valid a moment ago.
            assert http.get(f"{parts.path}?{parts.query}").status_code == 403
            # With the cookie the app works end to end.
            headers = {"Cookie": cookie}
            assert http.get("/", headers=headers).status_code == 200
            assert http.get("/health", headers=headers).json() == {"status": "ok"}
            created = http.post("/api/sessions", json={"path": "/"}, headers=headers)
            assert created.status_code == 200
            seen["session_id"] = created.json()["session_id"]
            # Wrong cookie and wrong Host are both refused.
            assert http.get("/", headers={"Cookie": "zolvane_desktop=nope"}).status_code == 403
            # Non-ASCII presented values are a generic 403, never a
            # crash: str compare_digest raises TypeError on them
            # (independent review finding).
            assert (
                http.get(
                    "/__zolvane_desktop__/launch",
                    params={"token": "tökén-üñïçødé"},
                ).status_code
                == 403
            )
            assert (
                http.get(
                    "/", headers={"Cookie": "zolvane_desktop=sécret-ü".encode("latin-1")}
                ).status_code
                == 403
            )
            assert http.get("/", headers={**headers, "Host": "attacker.example"}).status_code == 403

    fake = FakeWebview(on_start)
    run_desktop(make_app(), width=900, height=600, _webview=fake)

    # Window surface: app title by default, requested geometry.
    assert fake.create_args[0] == "Desktop Counter"
    assert fake.create_kwargs == {"width": 900, "height": 600}
    assert fake.start_kwargs == {"debug": False}
    # Loopback only, ephemeral port (never the web-mode 8000 by
    # construction: the OS picked it), reserved launch path.
    parts = seen["parts"]
    assert parts.hostname == "127.0.0.1"
    assert parts.port is not None and parts.port > 0
    assert parts.path == "/__zolvane_desktop__/launch"
    assert "token=" in parts.query
    # Shutdown: the port refuses connections and no server thread
    # survives the window closing.
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", parts.port), timeout=2)
    assert not [t for t in threading.enumerate() if t.name == "zolvane-desktop-server"]


def test_websocket_requires_the_gate_cookie() -> None:
    from websockets.exceptions import InvalidStatus
    from websockets.sync.client import connect

    def on_start(launch_url: str) -> None:
        parts = urlsplit(launch_url)
        base = f"http://{parts.netloc}"
        with httpx.Client(base_url=base, trust_env=False, timeout=10) as http:
            cookie = exchange(http, launch_url)
            created = http.post("/api/sessions", json={"path": "/"}, headers={"Cookie": cookie})
            session_id = created.json()["session_id"]
        ws_url = f"ws://{parts.netloc}/ws/{session_id}"
        # Knowing the session id is not enough without the gate cookie.
        with pytest.raises(InvalidStatus):
            connect(ws_url, open_timeout=5)
        with connect(ws_url, additional_headers={"Cookie": cookie}, open_timeout=5) as socket_conn:
            socket_conn.close()

    run_desktop(make_app(), _webview=FakeWebview(on_start))


def test_gate_composes_with_app_auth_hook() -> None:
    def auth(request: ui.AuthRequest) -> str | None:
        return "alice" if request.header("x-user") == "alice" else None

    def on_start(launch_url: str) -> None:
        parts = urlsplit(launch_url)
        with httpx.Client(base_url=f"http://{parts.netloc}", trust_env=False, timeout=10) as http:
            cookie = exchange(http, launch_url)
            # Gate cookie alone does not authenticate a principal:
            # the app's own hook still decides.
            refused = http.post("/api/sessions", json={"path": "/"}, headers={"Cookie": cookie})
            assert refused.status_code == 401
            allowed = http.post(
                "/api/sessions",
                json={"path": "/"},
                headers={"Cookie": cookie, "x-user": "alice"},
            )
            assert allowed.status_code == 200

    run_desktop(make_app(auth=auth), _webview=FakeWebview(on_start))


def test_custom_title_path_and_debug() -> None:
    def on_start(launch_url: str) -> None:
        parts = urlsplit(launch_url)
        with httpx.Client(base_url=f"http://{parts.netloc}", trust_env=False, timeout=10) as http:
            response = http.get(f"{parts.path}?{parts.query}")
            assert response.status_code == 303
            assert response.headers["location"] == "/"

    fake = FakeWebview(on_start)
    run_desktop(make_app(), title="My Window", debug=True, _webview=fake)
    assert fake.create_args[0] == "My Window"
    assert fake.start_kwargs == {"debug": True}


def test_window_failure_still_shuts_the_server_down() -> None:
    class ExplodingWebview(FakeWebview):
        def start(self, **kwargs: Any) -> None:
            raise RuntimeError("no display")

    fake = ExplodingWebview()
    with pytest.raises(RuntimeError, match="no display"):
        run_desktop(make_app(), _webview=fake)
    port = urlsplit(fake.create_args[1]).port
    assert port is not None
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=2)
    assert not [t for t in threading.enumerate() if t.name == "zolvane-desktop-server"]


def test_cli_desktop_wires_arguments(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    app_file = tmp_path / "app.py"
    app_file.write_text("import zolvane as ui\napp = ui.App(title='CLI')\n", encoding="utf-8")
    calls: dict[str, Any] = {}

    def fake_run_desktop(self: ui.App, **kwargs: Any) -> None:
        calls.update(kwargs)

    monkeypatch.setattr(ui.App, "run_desktop", fake_run_desktop)
    assert cli.main(["desktop", str(app_file), "--width", "800", "--debug"]) == 0
    assert calls == {"title": None, "width": 800, "height": 760, "debug": True}


def test_cli_desktop_missing_file_and_missing_extra(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any, capsys: Any
) -> None:
    assert cli.main(["desktop", str(tmp_path / "nope.py")]) == 1
    assert "app file not found" in capsys.readouterr().err

    app_file = tmp_path / "app.py"
    app_file.write_text("import zolvane as ui\napp = ui.App()\n", encoding="utf-8")

    def no_extra(self: ui.App, **kwargs: Any) -> None:
        raise DesktopError("desktop mode requires pywebview ... zolvane[desktop]")

    monkeypatch.setattr(ui.App, "run_desktop", no_extra)
    assert cli.main(["desktop", str(app_file)]) == 1
    assert "zolvane[desktop]" in capsys.readouterr().err
