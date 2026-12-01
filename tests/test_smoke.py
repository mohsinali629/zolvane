"""Phase 1 smoke tests: the package imports and the CLI stub runs."""

import zolvane
from zolvane.cli import main


def test_version_is_importable() -> None:
    assert isinstance(zolvane.__version__, str)
    assert zolvane.__version__


def test_cli_stub_runs(capsys) -> None:  # type: ignore[no-untyped-def]
    exit_code = main(["run", "app.py"])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "not yet implemented" in captured.out
