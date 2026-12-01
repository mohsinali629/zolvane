"""Unit tests for the protocol-2 tree differ (zolvane.differ), including
the measured patch-size budget: on a >=300-node tree, changing one text
node must produce a patch payload <= 10% of the full-tree payload.
"""

import json
from typing import Any

import zolvane as ui
from zolvane.differ import diff_trees
from zolvane.server import EventMessage, dispatch_event
from zolvane.session import SessionStore


def node(node_type: str, node_id: str, **props: Any) -> dict[str, Any]:
    return {"type": node_type, "id": node_id, "props": props}


def tree(*children: dict[str, Any]) -> dict[str, Any]:
    return {"type": "page", "theme": "system", "children": list(children)}


def test_identical_trees_produce_no_ops() -> None:
    old = tree(node("text", "el-0", text="hi"))
    assert diff_trees(old, old) == []


def test_single_prop_change_is_one_update_props_op() -> None:
    old = tree(node("text", "el-0", text="Count: 0"), node("button", "el-1", label="Go"))
    new = tree(node("text", "el-0", text="Count: 1"), node("button", "el-1", label="Go"))
    assert diff_trees(old, new) == [
        {"op": "update_props", "id": "el-0", "props": {"text": "Count: 1"}}
    ]


def test_update_props_contains_only_changed_props() -> None:
    old = tree(node("button", "el-0", label="Go", variant="danger"))
    new = tree(node("button", "el-0", label="Stop", variant="danger"))
    ops = diff_trees(old, new)
    assert ops == [{"op": "update_props", "id": "el-0", "props": {"label": "Stop"}}]


def test_insert_and_remove_ops() -> None:
    old = tree(node("text", "el-0", text="a"))
    new = tree(node("text", "el-0", text="a"), node("text", "el-1", text="b"))
    assert diff_trees(old, new) == [
        {"op": "insert", "parent_id": "root", "index": 1, "node": new["children"][1]}
    ]
    assert diff_trees(new, old) == [{"op": "remove", "id": "el-1"}]


def test_nested_insert_uses_parent_id() -> None:
    old = tree({**node("card", "el-0"), "children": [node("text", "el-1", text="a")]})
    new = tree(
        {
            **node("card", "el-0"),
            "children": [node("text", "el-1", text="a"), node("text", "el-2", text="b")],
        }
    )
    assert diff_trees(old, new) == [
        {"op": "insert", "parent_id": "el-0", "index": 1, "node": new["children"][0]["children"][1]}
    ]


def test_type_change_is_a_replace_op() -> None:
    old = tree(node("text", "el-0", text="a"))
    new = tree(node("heading", "el-0", text="a"))
    assert diff_trees(old, new) == [{"op": "replace", "id": "el-0", "node": new["children"][0]}]


def test_prop_key_added_or_removed_is_a_replace_op() -> None:
    old = tree(node("button", "el-0", label="Go"))
    new = tree(node("button", "el-0", label="Go", variant="danger"))
    ops = diff_trees(old, new)
    assert ops is not None and len(ops) == 1 and ops[0]["op"] == "replace"


def test_sibling_reorder_falls_back_to_none() -> None:
    old = tree(node("text", "el-0", text="a"), node("text", "el-1", text="b"))
    new = tree(node("text", "el-1", text="b"), node("text", "el-0", text="a"))
    assert diff_trees(old, new) is None


def test_theme_change_falls_back_to_none() -> None:
    old = tree(node("text", "el-0", text="a"))
    new = {**tree(node("text", "el-0", text="a")), "theme": "dark"}
    assert diff_trees(old, new) is None


def test_patch_size_budget_on_large_tree() -> None:
    """MEASURED BUDGET: >=300 nodes, one text changes -> patch <= 10%."""
    app = ui.App(title="Big")

    @app.page("/")
    def big(page: ui.Page) -> None:
        count = page.state.get("count", 0)
        page.text(f"Count: {count}")
        for index in range(320):
            page.text(f"Row number {index} with some descriptive text")

        def increment() -> None:
            page.state["count"] = page.state.get("count", 0) + 1

        page.button("Increment", on_click=increment)

    store = SessionStore()
    session = store.create("/")
    old_tree = app.render(session)
    node_count = len(old_tree["children"])
    assert node_count >= 300

    button_id = next(n["id"] for n in old_tree["children"] if n["type"] == "button")
    new_tree = dispatch_event(app, session, EventMessage(button_id, "click"))

    ops = diff_trees(old_tree, new_tree)
    assert ops is not None
    full_bytes = len(json.dumps({"type": "tree", "tree": new_tree, "effects": []}))
    patch_bytes = len(json.dumps({"type": "patch", "ops": ops, "effects": []}))
    assert ops == [
        {"op": "update_props", "id": old_tree["children"][0]["id"], "props": {"text": "Count: 1"}}
    ]
    assert patch_bytes <= 0.10 * full_bytes, (
        f"patch {patch_bytes}B vs full tree {full_bytes}B "
        f"({patch_bytes / full_bytes:.2%}) on a {node_count}-node tree"
    )
