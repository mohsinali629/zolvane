"""Smoke tests: the package imports and the CLI behaves sanely."""

import zolvane
from zolvane.cli import main


def test_version_is_importable() -> None:
    assert isinstance(zolvane.__version__, str)
    assert zolvane.__version__


def test_public_api_is_exported() -> None:
    assert zolvane.App is not None
    assert zolvane.Page is not None


def test_cli_reports_missing_app_file(capsys) -> None:  # type: ignore[no-untyped-def]
    exit_code = main(["run", "no-such-app-file.py"])
    captured = capsys.readouterr()
    assert exit_code != 0
    assert "not found" in captured.err


def test_cli_requires_a_command(capsys) -> None:  # type: ignore[no-untyped-def]
    exit_code = main([])
    captured = capsys.readouterr()
    assert exit_code == 2
    assert "usage" in captured.err.lower()
