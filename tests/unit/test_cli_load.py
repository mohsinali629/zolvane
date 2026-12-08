"""Unit tests: the CLI app loader (``zolvane.cli.load_app``)."""

import sys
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


def test_load_file_with_unknown_extension(tmp_path: Path) -> None:
    # A file the import system has no loader for (here: .txt) makes
    # spec_from_file_location return a spec with loader=None, which
    # load_app reports as "could not load a Python module".
    source = tmp_path / "app.txt"
    source.write_text(
        "import zolvane as ui\n\napp = ui.App(title='Txt')\n",
        encoding="utf-8",
    )
    with pytest.raises(AppLoadError, match="could not load a Python module"):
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


# -- Phase 9: loader hygiene ---------------------------------------------------


def test_failed_import_removes_module_from_sys_modules(tmp_path: Path) -> None:
    # A module that raises during import must not stay registered in
    # sys.modules: a half-initialised module under the loader's name
    # would poison later imports (and --reload retries) with the
    # broken state instead of re-executing the fixed file.
    source = tmp_path / "exploding.py"
    source.write_text("raise RuntimeError('boom at import')\n", encoding="utf-8")
    with pytest.raises(AppLoadError, match="failed to import"):
        load_app(source)
    assert "zolvane_app_exploding" not in sys.modules


def test_multiple_distinct_apps_without_app_attribute_fail_loudly(
    tmp_path: Path,
) -> None:
    # Two different App instances and no attribute named `app`: the
    # loader must not silently pick one — which app gets served is
    # the author's decision, so this is a clear error instead.
    source = tmp_path / "twoapps.py"
    source.write_text(
        "import zolvane as ui\n\nfirst = ui.App(title='First')\nsecond = ui.App(title='Second')\n",
        encoding="utf-8",
    )
    with pytest.raises(AppLoadError, match="multiple"):
        load_app(source)


def test_same_instance_under_two_names_is_accepted(tmp_path: Path) -> None:
    # The same instance bound to two names is ONE app, not two.
    source = tmp_path / "aliased.py"
    source.write_text(
        "import zolvane as ui\n\nfirst = ui.App(title='Only')\nsecond = first\n",
        encoding="utf-8",
    )
    app = load_app(source)
    assert app.title == "Only"


def test_app_attribute_wins_over_other_instances(tmp_path: Path) -> None:
    source = tmp_path / "named.py"
    source.write_text(
        "import zolvane as ui\n\nother = ui.App(title='Other')\napp = ui.App(title='Main')\n",
        encoding="utf-8",
    )
    app = load_app(source)
    assert app.title == "Main"
