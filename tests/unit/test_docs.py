"""Documentation accuracy tests (Phase 7, ADR 0010).

The docs are claims about the code, so the suite verifies them:

* **API completeness** — every public name is introspected from the
  package (``zolvane.__all__``, the public methods of ``Page`` and
  ``App``, the ``App`` constructor parameters, the ``UploadedFile``
  members, the public functions of ``zolvane.validators``) and must
  appear in ``docs/API.md``. Adding a public method without
  documenting it fails here.
* **Guide/tutorial code is real code** — every fenced ``python``
  block in ``docs/GUIDE.md`` and ``docs/TUTORIALS.md`` must compile,
  and every block that constructs an ``App`` is executed in a fresh
  namespace and must produce an ``App`` instance.

(Examples are covered separately in
``tests/integration/test_examples.py``.)
"""

import inspect
from pathlib import Path

import zolvane
from zolvane import validators
from zolvane.app import App, Page
from zolvane.session import UploadedFile

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCS = REPO_ROOT / "docs"


def python_blocks(markdown: str) -> list[str]:
    """Extract the contents of every ```python fenced block."""
    blocks: list[str] = []
    current: list[str] | None = None
    for line in markdown.splitlines():
        if current is None:
            if line.strip() == "```python":
                current = []
        elif line.strip() == "```":
            blocks.append("\n".join(current) + "\n")
            current = None
        else:
            current.append(line)
    return blocks


# -- API completeness -----------------------------------------------------------


def test_api_reference_documents_every_export() -> None:
    api = (DOCS / "API.md").read_text(encoding="utf-8")
    for name in zolvane.__all__:
        assert f"`{name}`" in api, f"zolvane.__all__ name {name!r} missing from API.md"


def test_api_reference_documents_every_page_method() -> None:
    api = (DOCS / "API.md").read_text(encoding="utf-8")
    methods = [
        name
        for name, _ in inspect.getmembers(Page, predicate=inspect.isfunction)
        if not name.startswith("_")
    ]
    assert methods, "introspection found no Page methods — the test itself is broken"
    for name in methods:
        assert f"page.{name}(" in api, f"Page.{name} missing from API.md"
    assert "page.state" in api, "page.state missing from API.md"


def test_api_reference_documents_app() -> None:
    api = (DOCS / "API.md").read_text(encoding="utf-8")
    for name in ("page", "builder_for", "render"):
        assert f"app.{name}(" in api, f"App.{name} missing from API.md"
    assert "app.paths" in api, "App.paths missing from API.md"
    parameters = [name for name in inspect.signature(App.__init__).parameters if name != "self"]
    assert parameters, "introspection found no App parameters — the test itself is broken"
    for name in parameters:
        assert f"`{name}`" in api, f"App parameter {name!r} missing from API.md"


def test_api_reference_documents_uploaded_file() -> None:
    api = (DOCS / "API.md").read_text(encoding="utf-8")
    methods = [
        name
        for name, _ in inspect.getmembers(UploadedFile, predicate=inspect.isfunction)
        if not name.startswith("_")
    ]
    assert methods, "introspection found no UploadedFile methods — test broken"
    for name in methods:
        assert f".{name}(" in api, f"UploadedFile.{name} missing from API.md"
    for attribute in ("name", "size", "content_type"):
        assert f"`{attribute}`" in api, f"UploadedFile.{attribute} missing from API.md"


def test_api_reference_documents_validators() -> None:
    api = (DOCS / "API.md").read_text(encoding="utf-8")
    functions = [
        name
        for name, fn in inspect.getmembers(validators, predicate=inspect.isfunction)
        if fn.__module__ == validators.__name__ and not name.startswith("_")
    ]
    assert functions, "introspection found no validator functions — test broken"
    for name in functions:
        assert f"validators.{name}(" in api, f"validators.{name} missing from API.md"
    assert "validators.Validator" in api, "validators.Validator missing from API.md"


# -- Guide / tutorial code blocks -------------------------------------------------


def test_guide_and_tutorial_code_blocks_compile_and_apps_run() -> None:
    for doc_name in ("GUIDE.md", "TUTORIALS.md"):
        markdown = (DOCS / doc_name).read_text(encoding="utf-8")
        blocks = python_blocks(markdown)
        assert len(blocks) >= 5, f"{doc_name}: suspiciously few python blocks ({len(blocks)})"
        for index, block in enumerate(blocks):
            location = f"{doc_name} block {index}"
            code = compile(block, location, "exec")  # SyntaxError fails the test
            if "App(" in block:
                namespace: dict[str, object] = {"__name__": "zolvane_docs_snippet"}
                exec(code, namespace)
                assert any(isinstance(value, App) for value in namespace.values()), (
                    f"{location} constructs an App but none resulted"
                )
