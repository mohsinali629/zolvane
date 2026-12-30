"""M6 Studio spike: builder logic, code generation, JSON round-trip.

Studio (``examples/studio.py``) is an example app, but its builder
logic is framework-adjacent code with a hard promise — the exported
Python actually runs — so it is unit-tested like framework code
(ADR 0019). The generated code is exec'd and its tree built, including
labels with quotes/backslashes/newlines that would break naive
string-templated codegen.
"""

import importlib.util
from contextlib import suppress
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import zolvane as ui
from zolvane.session import Session

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "examples"


def load_studio() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "zolvane_example_studio", EXAMPLES_DIR / "studio.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


studio = load_studio()

REQUIRED_TYPES = [
    "heading",
    "text",
    "button",
    "text_input",
    "select",
    "checkbox",
    "switch",
    "radio_group",
    "metric",
    "alert",
    "divider",
    "card",
    "row",
    "column",
    "grid",
]

CONTAINER_TYPES = ["card", "row", "column", "grid"]


def build_tree(app: ui.App) -> dict[str, Any]:
    return app.render(Session("test-session", "/"))


def nodes_of_type(node: dict[str, Any], node_type: str) -> list[dict[str, Any]]:
    found = [node] if node["type"] == node_type else []
    for child in node.get("children", []):
        found.extend(nodes_of_type(child, node_type))
    return found


# -- catalogue & builder logic ---------------------------------------------------


def test_catalogue_covers_the_core_component_set() -> None:
    assert list(studio.CATALOGUE) == REQUIRED_TYPES


def test_add_component_appends_with_defaults_and_unique_keys() -> None:
    design: list[dict[str, Any]] = []
    first = studio.add_component(design, "button", 1)
    second = studio.add_component(design, "button", 2)
    assert (first, second) == (1, 2)
    assert [comp["props"]["key"] for comp in design] == ["button", "button-2"]


def test_move_component_swaps_and_stops_at_the_ends() -> None:
    design = studio.default_design()
    assert studio.move_component(design, 1, -1) is False  # already first
    assert studio.move_component(design, 1, 1) is True
    assert [comp["uid"] for comp in design] == [2, 1, 3, 4]
    assert studio.move_component(design, 4, 1) is False  # already last


def test_duplicate_component_copies_below_with_uniquified_key() -> None:
    design = studio.default_design()
    copy_uid = studio.duplicate_component(design, 4, 99)
    assert copy_uid == 99
    assert [comp["uid"] for comp in design] == [1, 2, 3, 4, 99]
    assert design[3]["props"]["key"] == "say-hello"
    assert design[4]["props"]["key"] == "say-hello-copy"
    # The copy is deep: editing it does not touch the original.
    studio.update_prop(design, 99, "label", "Changed")
    assert design[3]["props"]["label"] == "Say hello"


def test_delete_component_selects_the_neighbour() -> None:
    design = studio.default_design()
    assert studio.delete_component(design, 2) == 3  # next takes its place
    assert studio.delete_component(design, 4) == 3  # deleting last selects new last
    assert studio.delete_component(design, 1) == 3
    assert studio.delete_component(design, 3) is None  # empty design, no selection
    assert design == []


def test_update_prop_and_summary() -> None:
    design = studio.default_design()
    studio.update_prop(design, 1, "text", "A very long heading that will not fit on the canvas")
    assert studio.component_summary(design[0]).startswith("Heading — A very long heading")
    assert studio.component_summary(design[0]).endswith("…")
    assert studio.component_summary({"uid": 9, "type": "divider", "props": {}}) == "Divider"


def test_sanitize_key_repairs_invalid_and_duplicate_keys() -> None:
    design = studio.default_design()
    assert studio.sanitize_key("  my key! ", design, 3) == "my-key"
    assert studio.sanitize_key("say-hello", design, 3) == "say-hello-2"  # taken by uid 4
    assert studio.sanitize_key("name", design, 3) == "name"  # its own key is fine
    assert studio.sanitize_key("", design, 3) == ""  # blank = positional identity
    assert studio.sanitize_key("!!!", design, 3) == ""


def test_parse_options_trims_dedupes_and_never_returns_empty() -> None:
    assert studio.parse_options("Free, Pro ,Free,, Team") == ["Free", "Pro", "Team"]
    assert studio.parse_options("") == ["Option 1"]
    assert studio.parse_options(" , ,") == ["Option 1"]


# -- code generation -------------------------------------------------------------


def representative_design() -> list[dict[str, Any]]:
    """Every catalogue type, with hostile strings that must not break codegen."""
    design: list[dict[str, Any]] = []
    for uid, kind in enumerate(REQUIRED_TYPES, start=1):
        studio.add_component(design, kind, uid)
    studio.update_prop(design, 1, "text", 'It\'s a "quoted" heading \\o/')
    studio.update_prop(design, 1, "level", 2)
    studio.update_prop(design, 2, "text", "Line one\nLine two")
    studio.update_prop(design, 3, "label", "Don't click")
    studio.update_prop(design, 3, "variant", "danger")
    studio.update_prop(design, 5, "options", ["O'Neil", 'Say "hi"', "Back\\slash"])
    studio.update_prop(design, 8, "options", ["Free", "Pro"])
    studio.update_prop(design, 9, "delta", "+12% this week")
    studio.update_prop(design, 10, "variant", "warning")
    return design


def test_generated_code_executes_and_builds_the_designed_tree() -> None:
    code = studio.generate_code(representative_design(), title="O'Brien's App")
    namespace: dict[str, Any] = {"__name__": "studio_generated"}
    exec(compile(code, "generated_app.py", "exec"), namespace)
    generated_app = namespace["app"]
    assert isinstance(generated_app, ui.App)

    tree = build_tree(generated_app)
    headings = nodes_of_type(tree, "heading")
    assert headings[0]["props"]["text"] == 'It\'s a "quoted" heading \\o/'
    assert headings[0]["props"]["level"] == 2
    texts = [node["props"]["text"] for node in nodes_of_type(tree, "text")]
    assert "Line one\nLine two" in texts
    buttons = nodes_of_type(tree, "button")
    assert buttons[0]["props"]["label"] == "Don't click"
    assert buttons[0]["props"]["variant"] == "danger"
    assert buttons[0]["id"] == "key-button"
    selects = nodes_of_type(tree, "select")
    assert selects[0]["props"]["options"] == ["O'Neil", 'Say "hi"', "Back\\slash"]
    assert nodes_of_type(tree, "radio_group")[0]["props"]["options"] == [
        {"value": "Free", "label": "Free"},
        {"value": "Pro", "label": "Pro"},
    ]
    assert nodes_of_type(tree, "metric")[0]["props"]["delta"] == "+12% this week"
    assert nodes_of_type(tree, "alert")[0]["props"]["variant"] == "warning"
    for kind in REQUIRED_TYPES:
        assert nodes_of_type(tree, kind), f"generated tree is missing a {kind}"


def test_generated_code_assigns_input_values_to_key_named_variables() -> None:
    code = studio.generate_code(studio.default_design())
    assert "_name = page.text_input(" in code
    assert 'key="name"' in code
    # Display components and buttons are not assigned.
    assert 'page.heading("Welcome")' in code
    assert 'ui.Design(accent="#7c3aed"' in code
    # Button handlers are honest TODO stubs, not fake-working lambdas.
    assert "# TODO: replace with your handler logic." in code
    assert "def on_say_hello_click() -> None:" in code
    assert "lambda" not in code


def test_generated_code_for_empty_design_still_runs() -> None:
    code = studio.generate_code([])
    namespace: dict[str, Any] = {"__name__": "studio_generated_empty"}
    exec(compile(code, "generated_empty.py", "exec"), namespace)
    tree = build_tree(namespace["app"])
    assert tree["children"], "empty design must still render a page"


def test_studio_app_itself_builds_with_palette_and_preview() -> None:
    tree = build_tree(studio.app)
    labels = [node["props"].get("label", "") for node in nodes_of_type(tree, "button")]
    assert "+ Heading" in labels
    assert "+ Radio group" in labels
    headings = [node["props"]["text"] for node in nodes_of_type(tree, "heading")]
    assert "Zolvane Studio" in headings
    assert "Welcome" in headings  # the starter design, live in the preview


# -- design JSON -----------------------------------------------------------------


def test_design_json_round_trip() -> None:
    design = representative_design()
    loaded = studio.design_from_json(studio.design_to_json(design))
    assert [comp["type"] for comp in loaded] == REQUIRED_TYPES
    assert [comp["uid"] for comp in loaded] == list(range(1, len(REQUIRED_TYPES) + 1))
    for original, restored in zip(design, loaded, strict=True):
        assert restored["props"] == original["props"]


def test_design_from_json_rejects_garbage_with_readable_errors() -> None:
    with pytest.raises(ValueError, match="not valid JSON"):
        studio.design_from_json("{nope")
    with pytest.raises(ValueError, match="components"):
        studio.design_from_json('{"version": 1}')
    with pytest.raises(ValueError, match="unknown type"):
        studio.design_from_json('{"components": [{"type": "carousel", "props": {}}]}')
    with pytest.raises(ValueError, match="variant"):
        studio.design_from_json(
            '{"components": [{"type": "button", "props": {"variant": "sparkly"}}]}'
        )
    with pytest.raises(ValueError, match="options"):
        studio.design_from_json('{"components": [{"type": "select", "props": {"options": "x"}}]}')


def test_design_from_json_repairs_keys_and_drops_unknown_props() -> None:
    loaded = studio.design_from_json(
        '{"components": ['
        '{"type": "button", "props": {"label": "A", "key": "go!", "onclick": "evil()"}},'
        '{"type": "button", "props": {"label": "B", "key": "go"}}'
        "]}"
    )
    assert [comp["props"]["key"] for comp in loaded] == ["go", "go-2"]
    assert "onclick" not in loaded[0]["props"]


def test_studio_dogfood_flow_add_edit_preview_export() -> None:
    """The spike's promise, end to end over the real dispatch path:
    palette click adds to the canvas, a property edit re-renders the
    preview and the exported code."""
    from starlette.testclient import TestClient

    from zolvane.server import create_app

    client = TestClient(create_app(studio.app))
    payload = client.post("/api/sessions", json={"path": "/"}).json()
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_json({"type": "event", "element_id": "key-palette-select", "event": "click"})
        tree = ws.receive_json()["tree"]
        canvas_labels = [node["props"].get("label", "") for node in nodes_of_type(tree, "button")]
        assert "Select — Choice" in canvas_labels
        assert nodes_of_type(tree, "select"), "preview should render the new select"

        # The new component (uid 5) is selected; edit its label.
        ws.send_json(
            {
                "type": "event",
                "element_id": "key-prop-label-5",
                "event": "change",
                "value": "Colour",
            }
        )
        tree = ws.receive_json()["tree"]
        preview_labels = [node["props"]["label"] for node in nodes_of_type(tree, "select")]
        assert "Colour" in preview_labels
        export = [
            node["props"]["value"]
            for node in nodes_of_type(tree, "textarea")
            if "Generated Python" in node["props"]["label"]
        ]
        assert export and 'page.select("Colour"' in export[0]


# -- independent-review criteria (budy) ------------------------------------------
# Round-trip equivalence carries the heaviest weight: what the preview
# shows is what the exported code builds, node-for-node.


def _preview_children(design: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The Live preview card's children from a Studio render of ``design``."""
    session = Session("preview-session", "/")
    session.state.update(
        design=design,
        selected=design[0]["uid"] if design else None,
        next_uid=len(design) + 1,
        app_title="My App",
        json_draft="",
        field_revision=0,
    )
    tree = studio.app.render(session)

    def find_card(node: dict[str, Any]) -> dict[str, Any] | None:
        if node["type"] == "card" and node["props"].get("title") == "Live preview":
            return node
        for child in node.get("children", []):
            found = find_card(child)
            if found is not None:
                return found
        return None

    card = find_card(tree)
    assert card is not None
    return card["children"]


def _normalised(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Node-for-node comparison shape: type + props + children, ids removed.

    Ids legitimately differ (preview keys derive from uid, exported
    keys from the design); everything user-visible must match.
    """
    return [
        {
            "type": node["type"],
            "props": node["props"],
            "children": _normalised(node.get("children", [])),
        }
        for node in nodes
    ]


def _exported_children(design: list[dict[str, Any]]) -> list[dict[str, Any]]:
    namespace: dict[str, Any] = {"__name__": "studio_round_trip"}
    exec(compile(studio.generate_code(design), "generated.py", "exec"), namespace)
    return build_tree(namespace["app"])["children"]


@pytest.mark.parametrize(
    "design_factory",
    [representative_design, studio.default_design, list],
    ids=["representative", "default", "empty"],
)
def test_round_trip_preview_tree_matches_exported_tree(design_factory: Any) -> None:
    design = design_factory()
    assert _normalised(_preview_children(design)) == _normalised(_exported_children(design))


def test_export_is_deterministic_byte_identical() -> None:
    design = representative_design()
    first = studio.generate_code(design, title="Same")
    assert studio.generate_code(design, title="Same") == first
    # A JSON save/load cycle does not change the export by one byte.
    reloaded = studio.design_from_json(studio.design_to_json(design))
    assert studio.generate_code(reloaded, title="Same") == first


def test_generated_code_passes_ruff_check_and_format(tmp_path: Path) -> None:
    import subprocess
    import sys

    generated = tmp_path / "generated_app.py"
    design = nested_design()
    studio.update_prop(
        design,
        7,
        "label",
        "A very long label that pushes the nested generated call "
        "past one hundred characters so wrapping must engage",
    )
    generated.write_text(studio.generate_code(design), encoding="utf-8")
    check = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--isolated",
            "--select",
            "E,F,I,UP,B,SIM",
            "--line-length",
            "100",
            str(generated),
        ],
        capture_output=True,
        text=True,
    )
    assert check.returncode == 0, check.stdout + check.stderr
    formatted = subprocess.run(
        [sys.executable, "-m", "ruff", "format", "--check", "--line-length", "100", str(generated)],
        capture_output=True,
        text=True,
    )
    assert formatted.returncode == 0, formatted.stdout + formatted.stderr
    code = generated.read_text(encoding="utf-8")
    assert "eval(" not in code and "exec(" not in code


def test_identifier_collisions_and_keywords_in_keys() -> None:
    design: list[dict[str, Any]] = []
    for uid, key in enumerate(["Save", "save", "my-key", "my_key", "class", "123go"], start=1):
        studio.add_component(design, "text_input", uid)
        studio.update_prop(design, uid, "key", key)
    code = studio.generate_code(design)
    namespace: dict[str, Any] = {"__name__": "studio_collisions"}
    exec(compile(code, "generated.py", "exec"), namespace)  # must parse and run
    for variable in ("_Save", "_save", "_my_key", "_my_key_2", "_class_", "_value_123go"):
        assert f"{variable} = page.text_input(" in code


def test_hostile_strings_are_inert_literals() -> None:
    design: list[dict[str, Any]] = []
    studio.add_component(design, "heading", 1)
    studio.update_prop(design, 1, "text", "\"\"\"triple\"\"\" and '''quotes'''")
    studio.add_component(design, "text", 2)
    studio.update_prop(design, 2, "text", "{page.state} {{braces}} ${template}")
    studio.add_component(design, "text", 3)
    studio.update_prop(design, 3, "text", "import os; os.system('echo pwned')")
    studio.add_component(design, "text", 4)
    studio.update_prop(design, 4, "text", "اردو متن 🎉 RTL مرحبا")
    studio.add_component(design, "select", 5)
    studio.update_prop(design, 5, "label", "class")
    studio.update_prop(design, 5, "options", ["def", "return", "None"])
    code = studio.generate_code(design, title='"; import os; #')
    namespace: dict[str, Any] = {"__name__": "studio_hostile"}
    exec(compile(code, "generated.py", "exec"), namespace)
    tree = build_tree(namespace["app"])
    texts = [node["props"]["text"] for node in nodes_of_type(tree, "text")]
    assert "{page.state} {{braces}} ${template}" in texts
    assert "import os; os.system('echo pwned')" in texts
    assert "اردو متن 🎉 RTL مرحبا" in texts
    assert (
        nodes_of_type(tree, "heading")[0]["props"]["text"] == "\"\"\"triple\"\"\" and '''quotes'''"
    )
    assert nodes_of_type(tree, "select")[0]["props"]["options"] == ["def", "return", "None"]
    assert _normalised(_preview_children(design)) == _normalised(tree["children"])


def test_numeric_and_boolean_edges() -> None:
    design: list[dict[str, Any]] = []
    for uid, value in enumerate(["0", "-1", "1e6", "true", "NaN"], start=1):
        studio.add_component(design, "metric", uid)
        studio.update_prop(design, uid, "value", value)
    studio.add_component(design, "checkbox", 10)
    studio.update_prop(design, 10, "value", True)
    studio.add_component(design, "switch", 11)
    studio.update_prop(design, 11, "value", True)
    tree_children = _exported_children(design)
    values = [node["props"]["value"] for node in tree_children if node["type"] == "metric"]
    assert values == ["0", "-1", "1e6", "true", "NaN"]  # strings stay strings, exactly
    assert _normalised(_preview_children(design)) == _normalised(tree_children)
    # JSON: heading level clamps, boolean level and non-boolean value reject.
    loaded = studio.design_from_json(
        '{"components": [{"type": "heading", "props": {"level": 99}},'
        ' {"type": "heading", "props": {"level": 0}}]}'
    )
    assert [comp["props"]["level"] for comp in loaded] == [3, 1]
    with pytest.raises(ValueError, match="level"):
        studio.design_from_json('{"components": [{"type": "heading", "props": {"level": true}}]}')
    with pytest.raises(ValueError, match="true or false"):
        studio.design_from_json('{"components": [{"type": "checkbox", "props": {"value": "yes"}}]}')


def test_studio_uses_no_private_framework_back_doors() -> None:
    source = (EXAMPLES_DIR / "studio.py").read_text(encoding="utf-8")
    assert "import zolvane as ui" in source
    for forbidden in (
        "zolvane.app",
        "zolvane.server",
        "zolvane.session",
        "._session",
        "._handlers",
    ):
        assert forbidden not in source, f"Studio must dogfood the public API, found {forbidden}"


def test_two_sessions_have_isolated_designs() -> None:
    from starlette.testclient import TestClient

    from zolvane.server import create_app

    client = TestClient(create_app(studio.app))
    first = client.post("/api/sessions", json={"path": "/"}).json()
    second = client.post("/api/sessions", json={"path": "/"}).json()
    with client.websocket_connect(f"/ws/{first['session_id']}") as ws:
        ws.send_json({"type": "event", "element_id": "key-palette-metric", "event": "click"})
        first_tree = ws.receive_json()["tree"]
    first_labels = [n["props"].get("label", "") for n in nodes_of_type(first_tree, "button")]
    assert "Metric — Active users" in first_labels
    second_labels = [n["props"].get("label", "") for n in nodes_of_type(second["tree"], "button")]
    assert "Metric — Active users" not in second_labels


def test_canvas_operations_never_produce_unexportable_state() -> None:
    import random

    rng = random.Random(20261225)
    design = studio.default_design()
    next_uid = 100
    for _step in range(80):
        action = rng.choice(["add", "move", "duplicate", "delete", "edit"])
        if action == "add" or not design:
            studio.add_component(design, rng.choice(REQUIRED_TYPES), next_uid)
            next_uid += 1
        elif action == "move":
            studio.move_component(design, rng.choice(design)["uid"], rng.choice([-1, 1]))
        elif action == "duplicate":
            studio.duplicate_component(design, rng.choice(design)["uid"], next_uid)
            next_uid += 1
        elif action == "delete":
            studio.delete_component(design, rng.choice(design)["uid"])
        else:
            comp = rng.choice(design)
            if "label" in comp["props"]:
                studio.update_prop(
                    design, comp["uid"], "label", rng.choice(["Save!", "x" * 60, ""])
                )
            if "key" in comp["props"]:
                cleaned = studio.sanitize_key(
                    rng.choice(["Save", "save", "a b", "", "class"]), design, comp["uid"]
                )
                studio.update_prop(design, comp["uid"], "key", cleaned)
            if "options" in comp["props"]:
                studio.update_prop(
                    design, comp["uid"], "options", studio.parse_options(rng.choice(["", "A,A,B"]))
                )
        keys = [c["props"]["key"] for c in design if c["props"].get("key")]
        assert len(keys) == len(set(keys)), f"duplicate keys after {action}: {keys}"
        code = studio.generate_code(design)
        namespace: dict[str, Any] = {"__name__": "studio_fuzz"}
        exec(compile(code, "generated.py", "exec"), namespace)
        build_tree(namespace["app"])  # renders: no duplicate/invalid key crash


def test_builder_controls_are_labelled_and_unambiguous() -> None:
    tree = build_tree(studio.app)
    buttons = nodes_of_type(tree, "button")
    assert all(node["props"].get("label") for node in buttons)
    labels = [node["props"]["label"] for node in buttons]
    for action in (
        "Move up",
        "Move down",
        "Indent",
        "Outdent",
        "Duplicate",
        "Delete",
        "Undo",
        "Redo",
    ):
        assert labels.count(action) == 1, f"{action} must appear once, not per canvas row"
    for kind in ("text_input", "textarea", "select", "switch"):
        assert all(node["props"].get("label") for node in nodes_of_type(tree, kind))


def test_design_json_rejects_unknown_version() -> None:
    import pytest

    with pytest.raises(ValueError, match="unsupported design version"):
        studio.design_from_json('{"version": 3, "components": []}')


# -- phase 2: nested containers ---------------------------------------------------


def nested_design() -> list[dict[str, Any]]:
    """Card > (heading, row > two buttons), grid > inputs, empty column."""
    design: list[dict[str, Any]] = []
    studio.add_component(design, "card", 1)
    studio.update_prop(design, 1, "title", "Profile")
    studio.add_component(design, "heading", 2, parent_uid=1)
    studio.update_prop(design, 2, "text", "Ada")
    studio.add_component(design, "row", 3, parent_uid=1)
    studio.add_component(design, "button", 4, parent_uid=3)
    studio.update_prop(design, 4, "label", "Save")
    studio.update_prop(design, 4, "key", "save")
    studio.add_component(design, "button", 5, parent_uid=3)
    studio.update_prop(design, 5, "label", "Cancel")
    studio.update_prop(design, 5, "key", "cancel")
    studio.add_component(design, "grid", 6)
    studio.update_prop(design, 6, "columns", 3)
    studio.add_component(design, "text_input", 7, parent_uid=6)
    studio.add_component(design, "checkbox", 8, parent_uid=6)
    studio.add_component(design, "column", 9)  # empty container
    return design


def test_add_into_container_and_palette_target_rules() -> None:
    design = nested_design()
    assert studio.count_components(design) == 9
    assert [comp["uid"] for comp in design[0]["children"]] == [2, 3]
    # Selected container receives children; selected leaf adds a sibling
    # inside its parent; top-level leaf / no selection adds at top.
    assert studio.add_target_uid(design, 1) == 1
    assert studio.add_target_uid(design, 4) == 3
    assert studio.add_target_uid(design, 9) == 9
    assert studio.add_target_uid(design, None) is None
    with pytest.raises(ValueError, match="cannot hold children"):
        studio.add_component(design, "text", 50, parent_uid=2)


def test_nested_move_indent_outdent_duplicate_delete() -> None:
    design = nested_design()
    # Move within parent only.
    assert studio.move_component(design, 5, -1) is True
    assert [c["uid"] for c in design[0]["children"][1]["children"]] == [5, 4]
    assert studio.move_component(design, 5, -1) is False  # end of its parent list
    # Outdent lands directly after the container.
    assert studio.outdent_component(design, 4) is True
    assert [c["uid"] for c in design[0]["children"]] == [2, 3, 4]
    assert studio.outdent_component(design, 1) is False  # already top level
    # Indent moves into the container directly above.
    assert studio.can_indent(design, 4) is True  # row (uid 3) is above it
    assert studio.indent_component(design, 4) is True
    assert [c["uid"] for c in design[0]["children"][1]["children"]] == [5, 4]
    assert studio.indent_component(design, 2) is False  # nothing above heading
    # Duplicate copies the subtree with fresh uids and uniquified keys.
    copy_uid = studio.duplicate_component(design, 1, 100)
    assert copy_uid == 100
    clone = design[1]
    assert [c["uid"] for c in studio.iter_components([clone])] == [100, 101, 102, 103, 104]
    keys = [c["props"]["key"] for c in studio.iter_components(design) if c["props"].get("key")]
    assert len(keys) == len(set(keys))
    assert "save-copy" in keys and "cancel-copy" in keys
    # Delete removes the subtree; selection lands on the next sibling.
    assert studio.delete_component(design, 100) == 6
    assert studio.count_components(design) == 9


def test_depth_cap_on_add_indent_and_load() -> None:
    design: list[dict[str, Any]] = []
    studio.add_component(design, "card", 1)
    parent = 1
    for uid in range(2, studio.MAX_DEPTH + 1):
        studio.add_component(design, "card", uid, parent_uid=parent)
        parent = uid
    with pytest.raises(ValueError, match="capped"):
        studio.add_component(design, "text", 99, parent_uid=parent)
    # Hostile JSON nesting past the cap is rejected, not recursed into.
    payload: dict[str, Any] = {"type": "text", "props": {}}
    for _ in range(studio.MAX_DEPTH + 2):
        payload = {"type": "card", "props": {}, "children": [payload]}
    import json as json_module

    with pytest.raises(ValueError, match="deeper"):
        studio.design_from_json(json_module.dumps({"version": 2, "components": [payload]}))


def test_max_depth_chain_json_round_trips_and_beyond_cap_rejected() -> None:
    # Regression: a card chain at exactly MAX_DEPTH (empty innermost
    # container) is reachable via add_component, so it must also
    # survive a JSON save/load cycle unchanged.
    design: list[dict[str, Any]] = []
    studio.add_component(design, "card", 1)
    parent = 1
    for uid in range(2, studio.MAX_DEPTH + 1):
        studio.add_component(design, "card", uid, parent_uid=parent)
        parent = uid
    reloaded = studio.design_from_json(studio.design_to_json(design))
    assert reloaded == design
    assert studio.generate_code(reloaded) == studio.generate_code(design)
    # A leaf inside the depth-MAX_DEPTH container would sit at
    # MAX_DEPTH + 1: rejected on the add path...
    with pytest.raises(ValueError, match="capped"):
        studio.add_component(design, "text", 99, parent_uid=parent)
    # ...and on the load path (MAX_DEPTH cards wrapping one leaf).
    import json as json_module

    payload: dict[str, Any] = {"type": "text", "props": {}}
    for _ in range(studio.MAX_DEPTH):
        payload = {"type": "card", "props": {}, "children": [payload]}
    with pytest.raises(ValueError, match="deeper"):
        studio.design_from_json(json_module.dumps({"version": 2, "components": [payload]}))


def test_nested_round_trip_preview_matches_export() -> None:
    design = nested_design()
    assert _normalised(_preview_children(design)) == _normalised(_exported_children(design))
    code = studio.generate_code(design)
    assert 'with page.card("Profile"):' in code
    assert "        with page.row():" in code
    assert "    with page.grid(columns=3):" in code
    assert "    with page.column():\n        pass" in code  # empty container
    # Deterministic, and a JSON cycle does not change a byte.
    reloaded = studio.design_from_json(studio.design_to_json(design))
    assert studio.generate_code(reloaded) == code


def test_hostile_strings_inside_containers_stay_inert() -> None:
    design: list[dict[str, Any]] = []
    studio.add_component(design, "card", 1)
    studio.update_prop(design, 1, "title", '"; import os; os.system("x") #')
    studio.add_component(design, "button", 2, parent_uid=1)
    studio.update_prop(design, 2, "label", '"""triple""" {braces} \\ مرحبا')
    studio.add_component(design, "text_input", 3, parent_uid=1)
    studio.update_prop(design, 3, "label", "class")
    code = studio.generate_code(design)
    namespace: dict[str, Any] = {"__name__": "studio_hostile_nested"}
    exec(compile(code, "generated.py", "exec"), namespace)
    tree = build_tree(namespace["app"])
    assert nodes_of_type(tree, "card")[0]["props"]["title"] == '"; import os; os.system("x") #'
    assert _normalised(_preview_children(design)) == _normalised(tree["children"])


def test_old_flat_version1_json_still_loads() -> None:
    loaded = studio.design_from_json(
        '{"version": 1, "components": ['
        '{"type": "heading", "props": {"text": "Hi", "level": 2}},'
        '{"type": "button", "props": {"label": "Go", "key": "go"}}]}'
    )
    assert [comp["type"] for comp in loaded] == ["heading", "button"]
    assert loaded[0]["props"] == {"text": "Hi", "level": 2}
    # And re-saving writes version 2.
    assert '"version": 2' in studio.design_to_json(loaded)


def test_nested_json_validation() -> None:
    # Unknown type / wrong-typed prop / children on a leaf / bad columns.
    with pytest.raises(ValueError, match="unknown type"):
        studio.design_from_json(
            '{"version": 2, "components": [{"type": "card", "props": {},'
            ' "children": [{"type": "carousel", "props": {}}]}]}'
        )
    with pytest.raises(ValueError, match="must be a string"):
        studio.design_from_json(
            '{"version": 2, "components": [{"type": "card", "props": {"title": 3}}]}'
        )
    with pytest.raises(ValueError, match="only containers"):
        studio.design_from_json(
            '{"version": 2, "components": [{"type": "text", "props": {},'
            ' "children": [{"type": "text", "props": {}}]}]}'
        )
    with pytest.raises(ValueError, match="columns"):
        studio.design_from_json(
            '{"version": 2, "components": [{"type": "grid", "props": {"columns": "3"}}]}'
        )
    with pytest.raises(ValueError, match="children must be a list"):
        studio.design_from_json(
            '{"version": 2, "components": [{"type": "card", "props": {}, "children": {}}]}'
        )
    # Total-node cap counts nested nodes, not just top-level ones.
    import json as json_module

    big = {
        "version": 2,
        "components": [
            {
                "type": "card",
                "props": {},
                "children": [{"type": "text", "props": {}}] * studio.MAX_COMPONENTS,
            }
        ],
    }
    with pytest.raises(ValueError, match="more than"):
        studio.design_from_json(json_module.dumps(big))
    # Grid columns clamp into 1..6 like heading level clamps into 1..3.
    loaded = studio.design_from_json(
        '{"version": 2, "components": [{"type": "grid", "props": {"columns": 99}}]}'
    )
    assert loaded[0]["props"]["columns"] == 6


# -- phase 2: undo / redo ----------------------------------------------------------


def test_undo_redo_history_semantics() -> None:
    history = studio.new_history()
    design = studio.default_design()
    assert studio.undo_history(history, design, 1) is None
    assert studio.redo_history(history, design, 1) is None

    studio.record_history(history, design, 1)
    studio.add_component(design, "card", 5)
    studio.record_history(history, design, 5)
    studio.delete_component(design, 1)

    restored = studio.undo_history(history, design, 2)
    assert restored is not None
    design, selected = restored
    assert [c["uid"] for c in studio.iter_components(design)] == [1, 2, 3, 4, 5]
    assert selected == 5  # selection restored from the snapshot

    restored = studio.undo_history(history, design, selected)
    assert restored is not None
    design, selected = restored
    assert [c["uid"] for c in design] == [1, 2, 3, 4]
    assert selected == 1

    restored = studio.redo_history(history, design, selected)
    assert restored is not None
    design, selected = restored
    assert [c["uid"] for c in studio.iter_components(design)] == [1, 2, 3, 4, 5]

    # A new mutation clears redo.
    studio.record_history(history, design, selected)
    assert history["redo"] == []
    assert studio.redo_history(history, design, selected) is None


def test_history_cap_drops_oldest_and_selection_never_dangles() -> None:
    history = studio.new_history()
    design: list[dict[str, Any]] = []
    for step in range(studio.HISTORY_LIMIT + 10):
        studio.record_history(history, design, 999)  # selection not in design
        studio.add_component(design, "divider", step + 1)
    assert len(history["undo"]) == studio.HISTORY_LIMIT
    restored = studio.undo_history(history, design, None)
    assert restored is not None
    _design, selected = restored
    assert selected is None  # snapshot selection was gone: cleared, not dangling


def test_studio_flow_nest_and_undo_over_dispatch() -> None:
    """End to end: palette adds a card, next add lands inside it
    (selected-container target), Undo removes it, Redo restores it."""
    from starlette.testclient import TestClient

    from zolvane.server import create_app

    client = TestClient(create_app(studio.app))
    payload = client.post("/api/sessions", json={"path": "/"}).json()
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:

        def click(element_id: str) -> dict[str, Any]:
            ws.send_json({"type": "event", "element_id": element_id, "event": "click"})
            return ws.receive_json()["tree"]

        tree = click("key-palette-card")
        labels = [n["props"].get("label", "") for n in nodes_of_type(tree, "button")]
        assert "Card — Card" in labels
        # Card is selected, so the heading lands inside it (canvas indents).
        tree = click("key-palette-heading")
        labels = [n["props"].get("label", "") for n in nodes_of_type(tree, "button")]
        assert "↳ Heading — Heading" in labels
        # Undo removes the heading; the card remains. Redo brings it back.
        tree = click("key-canvas-undo")
        labels = [n["props"].get("label", "") for n in nodes_of_type(tree, "button")]
        assert "↳ Heading — Heading" not in labels
        assert "Card — Card" in labels
        tree = click("key-canvas-redo")
        labels = [n["props"].get("label", "") for n in nodes_of_type(tree, "button")]
        assert "↳ Heading — Heading" in labels


def test_canvas_operations_with_nesting_and_undo_never_break_export() -> None:
    import random

    rng = random.Random(20261231)
    design = nested_design()
    history = studio.new_history()
    selected: int | None = 1
    next_uid = 100
    for _step in range(120):
        action = rng.choice(
            ["add", "move", "indent", "outdent", "duplicate", "delete", "edit", "undo", "redo"]
        )
        before = [c["uid"] for c in studio.iter_components(design)]
        if action == "undo":
            restored = studio.undo_history(history, design, selected)
            if restored is not None:
                design, selected = restored
        elif action == "redo":
            restored = studio.redo_history(history, design, selected)
            if restored is not None:
                design, selected = restored
        else:
            studio.record_history(history, design, selected)
            if action == "add" or not design:
                parent = studio.add_target_uid(design, selected)
                with suppress(ValueError):  # depth cap: add refused, design unchanged
                    selected = studio.add_component(
                        design, rng.choice(REQUIRED_TYPES), next_uid, parent_uid=parent
                    )
                next_uid += 1
            elif action == "move":
                studio.move_component(design, rng.choice(before), rng.choice([-1, 1]))
            elif action == "indent":
                studio.indent_component(design, rng.choice(before))
            elif action == "outdent":
                studio.outdent_component(design, rng.choice(before))
            elif action == "duplicate":
                target = rng.choice(before)
                comp = studio.find_component(design, target)
                assert comp is not None
                selected = studio.duplicate_component(design, target, next_uid)
                next_uid += studio.count_components([comp])
            elif action == "delete":
                selected = studio.delete_component(design, rng.choice(before))
            else:
                comp = rng.choice(list(studio.iter_components(design)))
                if "label" in comp["props"]:
                    studio.update_prop(design, comp["uid"], "label", rng.choice(["Save!", ""]))
                if "key" in comp["props"]:
                    cleaned = studio.sanitize_key(
                        rng.choice(["Save", "save", "a b", "", "class"]), design, comp["uid"]
                    )
                    studio.update_prop(design, comp["uid"], "key", cleaned)
        keys = [c["props"]["key"] for c in studio.iter_components(design) if c["props"].get("key")]
        assert len(keys) == len(set(keys)), f"duplicate keys after {action}: {keys}"
        assert studio.count_components(design) <= 2000
        code = studio.generate_code(design)
        namespace: dict[str, Any] = {"__name__": "studio_fuzz_nested"}
        exec(compile(code, "generated.py", "exec"), namespace)
        build_tree(namespace["app"])  # renders at any depth
        assert _normalised(_preview_children(design)) == _normalised(
            build_tree(namespace["app"])["children"]
        )
