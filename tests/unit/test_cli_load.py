"""Unit tests: the CLI app loader (``zolvane.cli.load_app``)."""

from pathlib import Path

import pytest

import zolvane as ui
from zolvane.cli import AppLoadError, load_app

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_load_counter_example() -> None:
    app = load_app(REPO_ROOT / "examples" / "counter.py")
    assert isinstance(app, ui.App)
    assert app.title == "Counter"
    assert app.paths == ["/"]


def test_load_missing_file(tmp_path: Path) -> None:
    with pytest.raises(AppLoadError, match="not found"):
        load_app(tmp_path / "nope.py")


def test_load_module_without_app(tmp_path: Path) -> None:
    source = tmp_path / "plain.py"
    source.write_text("VALUE = 42\n", encoding="utf-8")
    with pytest.raises(AppLoadError, match="no zolvane.App instance"):
        load_app(source)


def test_load_module_with_syntax_error(tmp_path: Path) -> None:
    source = tmp_path / "broken.py"
    source.write_text("def broken(:\n", encoding="utf-8")
    with pytest.raises(AppLoadError, match="failed to import"):
        load_app(source)


def test_load_finds_app_not_named_app(tmp_path: Path) -> None:
    source = tmp_path / "renamed.py"
    source.write_text(
        "import zolvane as ui\n\nmy_app = ui.App(title='Renamed')\n",
        encoding="utf-8",
    )
    app = load_app(source)
    assert app.title == "Renamed"
