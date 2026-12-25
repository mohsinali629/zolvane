"""Command-line interface for Zolvane.

``zolvane run app.py [--host 127.0.0.1] [--port 8000]`` loads an app file,
finds its :class:`zolvane.App` instance and serves it with uvicorn.

Options (Phase 5):

* ``--reload`` — development reload: edits to the app file restart the
  server automatically (uvicorn's reloader; requires ``watchfiles``,
  included in ``uvicorn[standard]``).
* ``--workers N`` — only ``1`` is accepted. Sessions live in process
  memory, so multi-worker serving would silently split sessions across
  processes; ``--workers 2`` is refused with a clear error instead of
  being silently accepted. See ``docs/DEPLOYMENT.md``.
* ``--open`` — open the app URL in a browser once the server is up.
* ``--proxy-headers`` — trust ``X-Forwarded-*`` headers from a reverse
  proxy (only behind a trusted proxy).
* ``ZOLVANE_HOST`` / ``ZOLVANE_PORT`` environment variables set the
  defaults for ``--host`` / ``--port``.

``zolvane desktop app.py [--title T] [--width N] [--height N]
[--debug]`` runs the same app file in a desktop window instead of a
browser (ADR 0016): loopback-only ephemeral port behind a
per-launch secret gate, pywebview window, clean shutdown on close.
Requires the ``zolvane[desktop]`` extra.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import re
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

import zolvane
from zolvane.app import App
from zolvane.server import create_app

# The app file path for --reload travels via this env var: uvicorn's
# reloader re-imports this module in a fresh process and calls
# :func:`_reload_app`, which re-loads the file — so edits take effect
# without restarting the command.
_RELOAD_APP_ENV = "ZOLVANE_RELOAD_APP_FILE"


class AppLoadError(Exception):
    """The app file could not be loaded or contains no ``App`` instance."""


def load_app(file_path: str | Path) -> App:
    """Import ``file_path`` as a module and return its ``App`` instance.

    The module-level attribute ``app`` is preferred; otherwise the
    module must define exactly one ``App`` instance (under any names)
    — more than one is ambiguous and fails loudly rather than serving
    whichever happened to be defined first (Phase 9). Raises
    :class:`AppLoadError` with a clear message on any failure.
    """
    path = Path(file_path)
    if not path.is_file():
        raise AppLoadError(f"app file not found: {path}")
    module_name = "zolvane_app_" + re.sub(r"\W", "_", path.stem)
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise AppLoadError(f"could not load a Python module from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        # Remove the half-initialised module (Phase 9): leaving it in
        # sys.modules would poison later imports — and --reload
        # retries — with the broken state instead of re-executing
        # the (possibly fixed) file.
        sys.modules.pop(module_name, None)
        raise AppLoadError(f"failed to import {path}: {exc}") from exc
    candidate = getattr(module, "app", None)
    if isinstance(candidate, App):
        return candidate
    instances = {id(value): value for value in vars(module).values() if isinstance(value, App)}
    if len(instances) == 1:
        return next(iter(instances.values()))
    if len(instances) > 1:
        raise AppLoadError(
            f"multiple zolvane.App instances found in {path} and none is named `app`; "
            "rename the one to serve to `app` (or keep only one App per file)"
        )
    raise AppLoadError(
        f"no zolvane.App instance found in {path} (expected a module-level `app = ui.App(...)`)"
    )


def _reload_app():  # type: ignore[no-untyped-def]
    """ASGI factory for ``--reload`` (see the module docstring)."""
    path = os.environ.get(_RELOAD_APP_ENV)
    if not path:
        raise RuntimeError(
            "zolvane --reload requires the ZOLVANE_RELOAD_APP_FILE environment variable"
        )
    return create_app(load_app(path))


def _port_in_use(host: str, port: int) -> bool:
    """Best-effort check: can we bind ``(host, port)`` right now?

    The socket family must match the host: an ``AF_INET`` socket cannot
    bind an IPv6 host (``"::"``, ``"::1"``) at all — the bind raises
    ``OSError`` for the address-family mismatch, which used to be
    misreported as "port in use" on a completely free port (Phase 8).
    """
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    try:
        with socket.socket(family, socket.SOCK_STREAM) as sock:
            sock.bind((host, port))
    except OSError:
        return True
    return False


def _open_browser_when_ready(url: str, host: str, port: int) -> None:
    """Open ``url`` in a browser once the server answers on ``(host, port)``.

    Runs in a daemon thread so ``zolvane run`` itself is unaffected if
    no browser is available; failure to open is reported, not fatal.
    """
    poll_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host

    def _poll() -> None:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                with socket.create_connection((poll_host, port), timeout=1):
                    break
            except OSError:
                time.sleep(0.3)
        else:
            print(
                f"zolvane: server did not come up; not opening {url}",
                file=sys.stderr,
            )
            return
        try:
            webbrowser.open(url)
        except Exception:
            print(f"zolvane: could not open a browser for {url}", file=sys.stderr)

    threading.Thread(target=_poll, daemon=True).start()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="zolvane", description="Zolvane — Python-first web UI framework"
    )
    parser.add_argument("--version", action="version", version=f"zolvane {zolvane.__version__}")
    subparsers = parser.add_subparsers(dest="command")
    run_parser = subparsers.add_parser("run", help="serve a Zolvane app file")
    run_parser.add_argument("file", help="path to the app file, e.g. app.py")
    run_parser.add_argument(
        "--host",
        default=os.environ.get("ZOLVANE_HOST", "127.0.0.1"),
        help="bind host (default 127.0.0.1; env ZOLVANE_HOST)",
    )
    run_parser.add_argument(
        "--port",
        type=int,
        default=os.environ.get("ZOLVANE_PORT", 8000),
        help="bind port (default 8000; env ZOLVANE_PORT)",
    )
    run_parser.add_argument(
        "--reload",
        action="store_true",
        help="reload the server when the app file changes (development only)",
    )
    run_parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="worker processes (only 1 is supported: sessions live in "
        "process memory, so multi-worker serving is refused)",
    )
    run_parser.add_argument(
        "--open",
        action="store_true",
        help="open the app URL in a browser once the server is up",
    )
    run_parser.add_argument(
        "--proxy-headers",
        action="store_true",
        help="trust X-Forwarded-* headers from a reverse proxy (only behind a trusted proxy)",
    )
    desktop_parser = subparsers.add_parser(
        "desktop", help="run a Zolvane app file in a desktop window (needs zolvane[desktop])"
    )
    desktop_parser.add_argument("file", help="path to the app file, e.g. app.py")
    desktop_parser.add_argument(
        "--title", default=None, help="window title (default: the app's title)"
    )
    desktop_parser.add_argument(
        "--width", type=int, default=1100, help="window width in pixels (default 1100)"
    )
    desktop_parser.add_argument(
        "--height", type=int, default=760, help="window height in pixels (default 760)"
    )
    desktop_parser.add_argument(
        "--debug", action="store_true", help="enable webview developer tools"
    )
    return parser


def _run_desktop(args: argparse.Namespace) -> int:
    """``zolvane desktop``: load the app file, open it in a window."""
    try:
        app = load_app(args.file)
    except AppLoadError as exc:
        print(f"zolvane: error: {exc}", file=sys.stderr)
        return 1
    from zolvane.desktop import DesktopError

    try:
        app.run_desktop(title=args.title, width=args.width, height=args.height, debug=args.debug)
    except (DesktopError, ValueError) as exc:
        print(f"zolvane: error: {exc}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    """Entry point for the ``zolvane`` console script."""
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse exits on --help / --version / bad arguments
        return int(exc.code or 0)
    if args.command not in ("run", "desktop"):
        parser.print_usage(sys.stderr)
        print("zolvane: error: a command is required ('run' or 'desktop')", file=sys.stderr)
        return 2
    if args.command == "desktop":
        return _run_desktop(args)
    if args.workers != 1:
        print(
            f"zolvane: error: --workers {args.workers} is not supported: "
            "sessions live in process memory, so Zolvane runs as a single "
            "worker process. Multi-worker serving would silently split "
            "sessions across processes. See docs/DEPLOYMENT.md.",
            file=sys.stderr,
        )
        return 2
    if not 1 <= args.port <= 65535:
        print(f"zolvane: error: --port {args.port} is not a valid port (1-65535)", file=sys.stderr)
        return 2
    try:
        app = load_app(args.file)
    except AppLoadError as exc:
        print(f"zolvane: error: {exc}", file=sys.stderr)
        return 1
    if _port_in_use(args.host, args.port):
        print(
            f"zolvane: error: port {args.port} on {args.host} is already in use "
            "(is another server running there?)",
            file=sys.stderr,
        )
        return 1
    import uvicorn

    url_host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    url = f"http://{url_host}:{args.port}"
    print(f"Serving {args.file} at {url} (Ctrl+C to stop)")
    if args.open:
        _open_browser_when_ready(url, args.host, args.port)
    try:
        if args.reload:
            os.environ[_RELOAD_APP_ENV] = str(Path(args.file).resolve())
            uvicorn.run(
                "zolvane.cli:_reload_app",
                host=args.host,
                port=args.port,
                factory=True,
                reload=True,
                reload_dirs=[str(Path(args.file).resolve().parent)],
                proxy_headers=args.proxy_headers,
            )
        else:
            uvicorn.run(
                create_app(app),
                host=args.host,
                port=args.port,
                proxy_headers=args.proxy_headers,
            )
    except OSError as exc:
        print(f"zolvane: error: could not start the server: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    # Covered by test_main_guard_runs_module, which runs
    # `python -m zolvane.cli` in a subprocess (in-process runpy
    # re-execution of an already-imported module warns).
    raise SystemExit(main())  # pragma: no cover
