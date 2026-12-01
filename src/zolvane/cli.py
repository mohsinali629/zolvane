"""Command-line interface for Zolvane.

``zolvane run app.py [--host 127.0.0.1] [--port 8000]`` loads an app file,
finds its :class:`zolvane.App` instance and serves it with uvicorn.
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import sys
from pathlib import Path

from zolvane.app import App
from zolvane.server import create_app


class AppLoadError(Exception):
    """The app file could not be loaded or contains no ``App`` instance."""


def load_app(file_path: str | Path) -> App:
    """Import ``file_path`` as a module and return its ``App`` instance.

    The module-level attribute ``app`` is preferred; otherwise the first
    ``App`` instance in the module namespace is used. Raises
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
        raise AppLoadError(f"failed to import {path}: {exc}") from exc
    candidate = getattr(module, "app", None)
    if isinstance(candidate, App):
        return candidate
    for value in vars(module).values():
        if isinstance(value, App):
            return value
    raise AppLoadError(
        f"no zolvane.App instance found in {path} (expected a module-level `app = ui.App(...)`)"
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="zolvane", description="Zolvane — Python-first web UI framework"
    )
    subparsers = parser.add_subparsers(dest="command")
    run_parser = subparsers.add_parser("run", help="serve a Zolvane app file")
    run_parser.add_argument("file", help="path to the app file, e.g. app.py")
    run_parser.add_argument("--host", default="127.0.0.1", help="bind host (default 127.0.0.1)")
    run_parser.add_argument("--port", type=int, default=8000, help="bind port (default 8000)")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point for the ``zolvane`` console script."""
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse exits on --help / bad arguments
        return int(exc.code or 0)
    if args.command != "run":
        parser.print_usage(sys.stderr)
        print("zolvane: error: a command is required (currently only 'run')", file=sys.stderr)
        return 2
    try:
        app = load_app(args.file)
    except AppLoadError as exc:
        print(f"zolvane: error: {exc}", file=sys.stderr)
        return 1
    import uvicorn

    print(f"Serving {args.file} at http://{args.host}:{args.port} (Ctrl+C to stop)")
    uvicorn.run(create_app(app), host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
