"""M6 Studio spike: builder logic, code generation, JSON round-trip.

Studio (``examples/studio.py``) is an example app, but its builder
logic is framework-adjacent code with a hard promise — the exported
Python actually runs — so it is unit-tested like framework code
(ADR 0019). The generated code is exec'd and its tree built, including
labels with quotes/backslashes/newlines that would break naive
string-templated codegen.
"""

import importlib.util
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
]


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
    generated.write_text(studio.generate_code(representative_design()), encoding="utf-8")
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
    for action in ("Move up", "Move down", "Duplicate", "Delete"):
        assert labels.count(action) == 1, f"{action} must appear once, not per canvas row"
    for kind in ("text_input", "textarea", "select", "switch"):
        assert all(node["props"].get("label") for node in nodes_of_type(tree, kind))


def test_design_json_rejects_unknown_version() -> None:
    import pytest

    with pytest.raises(ValueError, match="unsupported design version"):
        studio.design_from_json('{"version": 2, "components": []}')
