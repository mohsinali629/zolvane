"""Unit tests: the ``zolvane`` CLI surface (Phase 5 hardening).

Covers ``--version``, ``--workers`` refusal, ``--help``, error exits
for bad files / no-App modules, and the ZOLVANE_HOST/ZOLVANE_PORT env
defaults. Live-server behaviour (--reload, port-in-use) is in
``tests/e2e/test_cli_e2e.py``.

Phase 10 added coverage of the serve paths themselves (with
``uvicorn.run`` stubbed, so no real server starts): the plain and
``--reload`` invocations, ``--open`` wiring, a uvicorn ``OSError``
at startup, the ``--reload`` ASGI factory, the browser opener's
poll loop, and the ``__main__`` guard.
"""

import os
import re
import socket
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import uvicorn

from zolvane import __version__, cli
from zolvane.cli import (
    _RELOAD_APP_ENV,
    _open_browser_when_ready,
    _reload_app,
    load_app,
    main,
)
from zolvane.server import SecurityHeadersMiddleware

REPO_ROOT = Path(__file__).resolve().parents[2]
COUNTER = REPO_ROOT / "examples" / "counter.py"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_version(capsys) -> None:  # type: ignore[no-untyped-def]
    exit_code = main(["--version"])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert re.match(r"zolvane \d+\.\d+\.\d+", captured.out.strip())


def test_run_help(capsys) -> None:  # type: ignore[no-untyped-def]
    exit_code = main(["run", "--help"])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "--reload" in captured.out
    assert "--workers" in captured.out


def test_workers_two_refused(capsys) -> None:  # type: ignore[no-untyped-def]
    exit_code = main(["run", str(REPO_ROOT / "examples" / "counter.py"), "--workers", "2"])
    captured = capsys.readouterr()
    assert exit_code == 2
    assert "not supported" in captured.err
    assert "single" in captured.err


def test_workers_zero_refused(capsys) -> None:  # type: ignore[no-untyped-def]
    exit_code = main(["run", str(REPO_ROOT / "examples" / "counter.py"), "--workers", "0"])
    assert exit_code == 2


def test_invalid_port_refused(capsys) -> None:  # type: ignore[no-untyped-def]
    exit_code = main(["run", str(REPO_ROOT / "examples" / "counter.py"), "--port", "70000"])
    assert exit_code == 2


def test_missing_file_exits_one(capsys) -> None:  # type: ignore[no-untyped-def]
    exit_code = main(["run", "no-such-app-file.py"])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "not found" in captured.err


def test_no_app_module_exits_one(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    source = tmp_path / "plain.py"
    source.write_text("VALUE = 42\n", encoding="utf-8")
    exit_code = main(["run", str(source)])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "no zolvane.App instance" in captured.err


def test_import_failure_shows_underlying_error(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    source = tmp_path / "broken.py"
    source.write_text("raise RuntimeError('boom in app')\n", encoding="utf-8")
    exit_code = main(["run", str(source)])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "boom in app" in captured.err


def test_env_port_default(monkeypatch: pytest.MonkeyPatch, capsys) -> None:  # type: ignore[no-untyped-def]
    # The env var only changes the default; a missing file still errors
    # out before any server starts, so this is a safe way to observe it.
    monkeypatch.setenv("ZOLVANE_PORT", "not-a-port")
    exit_code = main(["run", "no-such-app-file.py"])
    captured = capsys.readouterr()
    assert exit_code == 2  # argparse rejects the non-integer default
    assert "invalid int value" in captured.err


def test_load_app_still_works() -> None:
    assert load_app(REPO_ROOT / "examples" / "counter.py").title == "Counter"


# -- Phase 10: serve paths (uvicorn.run stubbed; no real server) --------------


def _record_uvicorn_run(monkeypatch: pytest.MonkeyPatch) -> list:  # type: ignore[no-untyped-def]
    calls: list = []
    monkeypatch.setattr(uvicorn, "run", lambda *a, **kw: calls.append((a, kw)))
    return calls


def test_main_serves_app(monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    calls = _record_uvicorn_run(monkeypatch)
    port = free_port()
    exit_code = main(["run", str(COUNTER), "--port", str(port), "--proxy-headers"])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert f"Serving {COUNTER} at http://127.0.0.1:{port}" in captured.out
    ((args, kwargs),) = calls
    # create_app's return: the ASGI app (Starlette wrapped in the
    # security-headers middleware), not an import string.
    assert isinstance(args[0], SecurityHeadersMiddleware)
    assert kwargs == {"host": "127.0.0.1", "port": port, "proxy_headers": True}


def test_main_env_defaults_reach_uvicorn(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    # ZOLVANE_HOST / ZOLVANE_PORT are read when the parser is built,
    # so setting them before main() must carry through to uvicorn.
    calls = _record_uvicorn_run(monkeypatch)
    port = free_port()
    monkeypatch.setenv("ZOLVANE_HOST", "127.0.0.1")
    monkeypatch.setenv("ZOLVANE_PORT", str(port))
    exit_code = main(["run", str(COUNTER)])
    assert exit_code == 0
    ((_args, kwargs),) = calls
    assert kwargs["host"] == "127.0.0.1"
    assert kwargs["port"] == port  # argparse converts the string default to int
    assert kwargs["proxy_headers"] is False


def test_main_open_flag_wires_browser_opener(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _record_uvicorn_run(monkeypatch)
    opened: list = []
    monkeypatch.setattr(cli, "_open_browser_when_ready", lambda *a: opened.append(a))
    port = free_port()
    exit_code = main(["run", str(COUNTER), "--port", str(port), "--open"])
    assert exit_code == 0
    assert opened == [(f"http://127.0.0.1:{port}", "127.0.0.1", port)]


def test_main_reload_uses_factory_and_sets_env(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    calls = _record_uvicorn_run(monkeypatch)
    monkeypatch.delenv(_RELOAD_APP_ENV, raising=False)
    port = free_port()
    try:
        exit_code = main(["run", str(COUNTER), "--port", str(port), "--reload"])
        assert os.environ[_RELOAD_APP_ENV] == str(COUNTER.resolve())
    finally:
        os.environ.pop(_RELOAD_APP_ENV, None)
    assert exit_code == 0
    ((args, kwargs),) = calls
    assert args == ("zolvane.cli:_reload_app",)
    assert kwargs["factory"] is True
    assert kwargs["reload"] is True
    assert kwargs["reload_dirs"] == [str(COUNTER.resolve().parent)]


def test_main_port_in_use_exits_one(monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    # The subprocess version is in tests/e2e/test_cli_e2e.py; this
    # covers main()'s refusal branch in-process.
    monkeypatch.setattr(cli, "_port_in_use", lambda _host, _port: True)
    exit_code = main(["run", str(COUNTER), "--port", str(free_port())])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "already in use" in captured.err


def test_main_uvicorn_oserror_exits_one(monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    def boom(*_a: object, **_kw: object) -> None:
        raise OSError("address already in use")

    monkeypatch.setattr(uvicorn, "run", boom)
    exit_code = main(["run", str(COUNTER), "--port", str(free_port())])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "could not start the server" in captured.err


def test_main_guard_runs_module() -> None:
    # `python -m zolvane.cli --version` executes the __main__ guard.
    # A subprocess is used deliberately: runpy in-process re-executes
    # a module that is already in sys.modules (imported above), which
    # raises a RuntimeWarning — and a real interpreter invocation is
    # the stronger proof of the guard anyway.
    result = subprocess.run(
        [sys.executable, "-m", "zolvane.cli", "--version"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0
    assert result.stdout.strip() == f"zolvane {__version__}"
    assert result.stderr == ""


# -- Phase 10: the --reload ASGI factory ---------------------------------------


def test_reload_app_requires_env_var(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(_RELOAD_APP_ENV, raising=False)
    with pytest.raises(RuntimeError, match="ZOLVANE_RELOAD_APP_FILE"):
        _reload_app()


def test_reload_app_builds_asgi_app(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(_RELOAD_APP_ENV, str(COUNTER))
    assert isinstance(_reload_app(), SecurityHeadersMiddleware)


# -- Phase 10: the --open browser poll loop -------------------------------------


class _SyncThread:
    """Run the poll target inline instead of in a real thread."""

    def __init__(self, target=None, daemon=None) -> None:  # type: ignore[no-untyped-def]
        self._target = target

    def start(self) -> None:
        assert self._target is not None
        self._target()


class _Conn:
    def __enter__(self) -> "_Conn":
        return self

    def __exit__(self, *_exc: object) -> bool:
        return False


def _patch_poll(monkeypatch: pytest.MonkeyPatch, connect, open_) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(cli, "threading", SimpleNamespace(Thread=_SyncThread))
    monkeypatch.setattr(cli, "socket", SimpleNamespace(create_connection=connect))
    monkeypatch.setattr(cli, "webbrowser", SimpleNamespace(open=open_))


def test_open_browser_when_ready_success(monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    seen: list = []
    opened: list = []

    def connect(address, timeout=None):  # type: ignore[no-untyped-def]
        seen.append(address)
        return _Conn()

    _patch_poll(monkeypatch, connect, opened.append)
    # A wildcard bind host is polled via loopback.
    _open_browser_when_ready("http://127.0.0.1:8123", "0.0.0.0", 8123)
    assert seen == [("127.0.0.1", 8123)]
    assert opened == ["http://127.0.0.1:8123"]
    assert capsys.readouterr().err == ""


def test_open_browser_when_ready_browser_failure(monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    def bad_open(_url: str) -> None:
        raise RuntimeError("no browser")

    _patch_poll(monkeypatch, lambda _addr, timeout=None: _Conn(), bad_open)
    _open_browser_when_ready("http://127.0.0.1:8123", "127.0.0.1", 8123)
    assert "could not open a browser" in capsys.readouterr().err


def test_open_browser_when_ready_server_never_comes_up(monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    def connect(_address, timeout=None):  # type: ignore[no-untyped-def]
        raise OSError("connection refused")

    class FakeTime:
        # Deadline call returns 0 (deadline 15), the first loop check
        # returns 1 (one failed connect + sleep happens), the next
        # returns 100 (deadline passed -> the "did not come up" path).
        def __init__(self) -> None:
            self._values = iter([0.0, 1.0, 100.0])

        def monotonic(self) -> float:
            return next(self._values, 100.0)

        def sleep(self, _seconds: float) -> None:
            pass

    _patch_poll(monkeypatch, connect, lambda _url: None)
    monkeypatch.setattr(cli, "time", FakeTime())
    _open_browser_when_ready("http://127.0.0.1:8123", "127.0.0.1", 8123)
    assert "did not come up" in capsys.readouterr().err
