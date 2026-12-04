"""Unit tests: the ``zolvane`` CLI surface (Phase 5 hardening).

Covers ``--version``, ``--workers`` refusal, ``--help``, error exits
for bad files / no-App modules, and the ZOLVANE_HOST/ZOLVANE_PORT env
defaults. Live-server behaviour (--reload, port-in-use) is in
``tests/e2e/test_cli_e2e.py``.
"""

import re
from pathlib import Path

import pytest

from zolvane.cli import load_app, main

REPO_ROOT = Path(__file__).resolve().parents[2]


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
