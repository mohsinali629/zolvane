"""Unit tests: M4 key helpers + typed design tokens (ADR 0017).

Key helpers: ``page.key_scope(...)`` prefixes explicit keys, and
unkeyed fields/submit inside a keyed form derive keys from the form
key + label slug. Manual keys and positional identity outside those
paths must render exactly as before.

Design: ``ui.Design`` validation (format, contrast with measured
ratios), deterministic derivation for both themes, tree emission,
and the differ's full-tree fallback when design tokens change.
Browser application of the tokens is covered by
``frontend/src/m4.test.tsx``.
"""

from typing import Any

import pytest

import zolvane as ui
from zolvane.differ import diff_trees
from zolvane.session import Session


def render(app: ui.App, session: Session | None = None) -> tuple[Session, dict[str, Any]]:
    session = session or Session(session_id="test-session", path="/")
    return session, app.render(session)


def walk(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for node in nodes:
        found.append(node)
        found.extend(walk(node.get("children", [])))
    return found


def ids_of(tree: dict[str, Any], node_type: str) -> list[str]:
    return [node["id"] for node in walk(tree["children"]) if node["type"] == node_type]


# -- key_scope ------------------------------------------------------------------


def test_key_scope_prefixes_explicit_keys_and_nests() -> None:
    app = ui.App(title="Scoped")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.button("Outside", key="save", on_click=lambda: None)
        with page.key_scope("record 42"):
            page.button("Inside", key="save", on_click=lambda: None)
            with page.key_scope("detail"):
                page.button("Nested", key="save", on_click=lambda: None)

    _session, tree = render(app)
    assert ids_of(tree, "button") == [
        "key-save",
        "key-record-42--save",
        "key-record-42--detail--save",
    ]


def test_key_scope_slugifies_and_validates_parts() -> None:
    app = ui.App(title="Slug")

    @app.page("/")
    def home(page: ui.Page) -> None:
        with page.key_scope("Project: Atlas (v2)!", 7):
            page.button("Go", key="go", on_click=lambda: None)

    _session, tree = render(app)
    assert ids_of(tree, "button") == ["key-project-atlas-v2--7--go"]

    page = ui.Page(Session(session_id="s", path="/"))
    with pytest.raises(ValueError, match="at least one part"):
        page.key_scope()
    with pytest.raises(ValueError, match="no letters or digits"):
        page.key_scope("!!!")
    with pytest.raises(ValueError, match="strings or ints"):
        page.key_scope(1.5)  # type: ignore[arg-type]


def test_key_scope_duplicate_still_raises() -> None:
    app = ui.App(title="Dup")

    @app.page("/")
    def home(page: ui.Page) -> None:
        with page.key_scope("p1"):
            page.button("One", key="save", on_click=lambda: None)
            page.button("Two", key="save", on_click=lambda: None)

    with pytest.raises(ValueError, match="duplicate key 'p1--save'"):
        render(app)


def test_unkeyed_elements_in_scope_stay_positional() -> None:
    app = ui.App(title="Positional")

    @app.page("/")
    def home(page: ui.Page) -> None:
        with page.key_scope("p1"):
            page.text_input("Name")
            page.button("Go", on_click=lambda: None)

    _session, tree = render(app)
    assert ids_of(tree, "text_input") == ["el-0"]
    assert ids_of(tree, "button") == ["el-1"]


# -- form field key derivation ----------------------------------------------------


def test_keyed_form_derives_field_and_submit_keys() -> None:
    app = ui.App(title="Form")

    @app.page("/")
    def home(page: ui.Page) -> None:
        with page.key_scope("p1"):  # noqa: SIM117 - form node is created at call time
            with page.form(on_submit=lambda: None, key="edit"):
                page.text_input("Project name")
                page.select("Status", ["Active", "Draft"])
                page.checkbox("Archived")
                page.submit_button("Save changes")

    _session, tree = render(app)
    assert ids_of(tree, "form") == ["key-p1--edit"]
    assert ids_of(tree, "text_input") == ["key-p1--edit--project-name"]
    assert ids_of(tree, "select") == ["key-p1--edit--status"]
    assert ids_of(tree, "checkbox") == ["key-p1--edit--archived"]
    assert ids_of(tree, "submit_button") == ["key-p1--edit--save-changes"]


def test_unkeyed_form_keeps_positional_fields() -> None:
    app = ui.App(title="Plain form")

    @app.page("/")
    def home(page: ui.Page) -> None:
        with page.form(on_submit=lambda: None):
            page.text_input("Name")
            page.submit_button("Save")

    _session, tree = render(app)
    assert ids_of(tree, "text_input") == ["el-1"]
    assert ids_of(tree, "submit_button") == ["el-2"]


def test_explicit_field_key_wins_over_derivation() -> None:
    app = ui.App(title="Explicit")

    @app.page("/")
    def home(page: ui.Page) -> None:
        with page.key_scope("p1"):  # noqa: SIM117 - form node is created at call time
            with page.form(on_submit=lambda: None, key="edit"):
                page.text_input("Project name", key="title")

    _session, tree = render(app)
    assert ids_of(tree, "text_input") == ["key-p1--title"]


def test_derived_drafts_are_per_record() -> None:
    """The Inbox property: same form, two scopes, separate drafts."""
    app = ui.App(title="Records")
    current = {"id": "p1"}

    @app.page("/")
    def home(page: ui.Page) -> None:
        with page.key_scope(current["id"]):  # noqa: SIM117 - see above
            with page.form(on_submit=lambda: None, key="edit"):
                page.text_input("Name", value=f"seed-{current['id']}")

    session, tree = render(app)
    assert ids_of(tree, "text_input") == ["key-p1--edit--name"]
    session.inputs["key-p1--edit--name"] = "draft for p1"
    current["id"] = "p2"
    _session, tree = render(app, session)
    field = [n for n in walk(tree["children"]) if n["type"] == "text_input"][0]
    assert field["id"] == "key-p2--edit--name"
    assert field["props"]["value"] == "seed-p2"  # p1's draft did not leak
    current["id"] = "p1"
    _session, tree = render(app, session)
    field = [n for n in walk(tree["children"]) if n["type"] == "text_input"][0]
    assert field["props"]["value"] == "draft for p1"


def test_duplicate_labels_in_keyed_form_raise_clearly() -> None:
    app = ui.App(title="Dup labels")

    @app.page("/")
    def home(page: ui.Page) -> None:
        with page.form(on_submit=lambda: None, key="edit"):
            page.text_input("Name")
            page.text_input("Name")

    with pytest.raises(ValueError, match="duplicate key 'edit--name'"):
        render(app)


def test_unsluggable_label_in_keyed_form_raises() -> None:
    app = ui.App(title="Symbols")

    @app.page("/")
    def home(page: ui.Page) -> None:
        with page.form(on_submit=lambda: None, key="edit"):
            page.text_input("!!!")

    with pytest.raises(ValueError, match="explicit key="):
        render(app)


# -- Design validation ------------------------------------------------------------


def test_design_defaults_change_nothing() -> None:
    assert ui.Design().tokens() == {}
    app = ui.App(title="Plain", design=ui.Design())

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.text("hi")

    _session, tree = render(app)
    assert "design" not in tree


def test_design_accent_derives_both_themes() -> None:
    tokens = ui.Design(accent="#0f766e").tokens()
    assert tokens["light"]["--zv-color-accent"] == "#0f766e"
    assert tokens["light"]["--zv-color-on-accent"] == "#ffffff"
    assert tokens["light"]["--zv-color-focus-ring"] == "#0f766e"
    # Dark accent is a lightened derivation, on-accent flips dark.
    assert tokens["dark"]["--zv-color-accent"] != "#0f766e"
    assert tokens["dark"]["--zv-color-on-accent"] == "#101216"
    for theme in ("light", "dark"):
        assert set(tokens[theme]) == {
            "--zv-color-accent",
            "--zv-color-accent-hover",
            "--zv-color-accent-soft",
            "--zv-color-on-accent",
            "--zv-color-focus-ring",
        }


def test_design_explicit_accent_dark_and_short_hex() -> None:
    tokens = ui.Design(accent="#45c", accent_dark="#a5a5f5").tokens()
    assert tokens["light"]["--zv-color-accent"] == "#4455cc"
    assert tokens["dark"]["--zv-color-accent"] == "#a5a5f5"
    dark_only = ui.Design(accent_dark="#a5a5f5").tokens()
    assert set(dark_only) == {"dark"}


def test_design_radius_and_density_tokens() -> None:
    tokens = ui.Design(radius="pill", density="touch").tokens()
    for theme in ("light", "dark"):
        assert tokens[theme]["--zv-radius-md"] == "999px"
        assert tokens[theme]["--zv-control-height"] == "2.75rem"
    assert ui.Design(density="compact").tokens()["light"]["--zv-control-height"] == "2.25rem"


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"accent": "teal"}, "hex colour"),
        ({"accent": "#12345"}, "hex colour"),
        ({"accent": "#facc15"}, "fails WCAG contrast in the light theme"),
        ({"accent": "#ffffff"}, "button label on accent is 1.00:1"),
        ({"accent_dark": "#333333"}, "fails WCAG contrast in the dark theme"),
        ({"radius": "round"}, "Design.radius"),
        ({"density": "cozy"}, "Design.density"),
    ],
)
def test_design_validation_errors(kwargs: dict[str, Any], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        ui.Design(**kwargs)


def test_app_design_type_checked_and_emitted() -> None:
    with pytest.raises(TypeError, match="zolvane.Design"):
        ui.App(title="Bad", design={"accent": "#0f766e"})  # type: ignore[arg-type]
    app = ui.App(title="Branded", design=ui.Design(accent="#0f766e", radius="rounded"))

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.text("hi")

    _session, tree = render(app)
    assert tree["design"]["light"]["--zv-color-accent"] == "#0f766e"
    assert tree["design"]["dark"]["--zv-radius-md"] == "12px"


def test_differ_falls_back_when_design_changes() -> None:
    base: dict[str, Any] = {"type": "page", "theme": "system", "children": []}
    branded = {**base, "design": {"light": {"--zv-color-accent": "#0f766e"}}}
    assert diff_trees(base, branded) is None
    assert diff_trees(branded, dict(branded)) == []
