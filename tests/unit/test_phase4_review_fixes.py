"""Regression tests for the Phase 4 independent-review fixes:

* B1 — a keyed element that moves to a DIFFERENT parent between two
  trees must make the differ fall back to a full tree (id-matched ops
  would otherwise corrupt the client's tree).
* S6 — duplicate element ids ANYWHERE in a tree (not just within one
  sibling list) must make the differ fall back.
* S5 — change-validation gating: a field's validator runs on `change`
  only once the field has been validated before (an error state, or a
  submit attempt on its form). Before any submit attempt, changing a
  field must NOT produce a validation error.
"""

from typing import Any

import zolvane as ui
from zolvane.differ import diff_trees
from zolvane.server import EventMessage, dispatch_event
from zolvane.session import Session, SessionStore


def node(node_type: str, node_id: str, **props: Any) -> dict[str, Any]:
    return {"type": node_type, "id": node_id, "props": props}


def container(node_type: str, node_id: str, *children: dict[str, Any]) -> dict[str, Any]:
    return {**node(node_type, node_id), "children": list(children)}


def tree(*children: dict[str, Any]) -> dict[str, Any]:
    return {"type": "page", "theme": "system", "children": list(children)}


# -- B1: cross-parent moves fall back ---------------------------------------


def test_cross_parent_move_top_level_into_card_falls_back() -> None:
    old = tree(
        node("text", "key-msg", text="hello"),
        container("card", "el-card", node("text", "el-other", text="x")),
    )
    new = tree(
        container(
            "card",
            "el-card",
            node("text", "el-other", text="x"),
            node("text", "key-msg", text="hello"),
        )
    )
    assert diff_trees(old, new) is None


def test_cross_parent_move_card_to_top_level_falls_back() -> None:
    old = tree(
        container(
            "card",
            "el-card",
            node("text", "el-other", text="x"),
            node("text", "key-msg", text="hello"),
        )
    )
    new = tree(
        node("text", "key-msg", text="hello"),
        container("card", "el-card", node("text", "el-other", text="x")),
    )
    assert diff_trees(old, new) is None


def test_cross_parent_move_between_two_cards_falls_back() -> None:
    old = tree(
        container("card", "el-a", node("text", "key-msg", text="hello")),
        container("card", "el-b", node("text", "el-other", text="x")),
    )
    new = tree(
        container("card", "el-a", node("text", "el-other", text="x")),
        container("card", "el-b", node("text", "key-msg", text="hello")),
    )
    assert diff_trees(old, new) is None


def test_same_parent_nested_change_still_patches() -> None:
    """Control: the global checks must not break ordinary nested diffs."""
    old = tree(container("card", "el-card", node("text", "key-msg", text="hello")))
    new = tree(container("card", "el-card", node("text", "key-msg", text="goodbye")))
    assert diff_trees(old, new) == [
        {"op": "update_props", "id": "key-msg", "props": {"text": "goodbye"}}
    ]


# -- S6: duplicate ids anywhere fall back ------------------------------------


def test_duplicate_ids_under_different_parents_fall_back() -> None:
    dup = tree(
        container("card", "el-a", node("text", "el-dup", text="one")),
        container("card", "el-b", node("text", "el-dup", text="two")),
    )
    clean = tree(node("text", "el-0", text="ok"))
    assert diff_trees(dup, clean) is None  # duplicates in the old tree
    assert diff_trees(clean, dup) is None  # duplicates in the new tree
    assert diff_trees(dup, dup) is None  # duplicates in both


def test_duplicate_ids_in_nested_sibling_lists_fall_back() -> None:
    dup = tree(
        container(
            "card",
            "el-a",
            container("card", "el-b", node("text", "el-x", text="1")),
            node("text", "el-x", text="2"),
        )
    )
    assert diff_trees(dup, dup) is None


# -- S5: change-validation gating ---------------------------------------------


def make_form_app() -> ui.App:
    app = ui.App(title="Gated form")

    @app.page("/")
    def signup(page: ui.Page) -> None:
        def submit() -> None:
            page.state["done"] = True

        with page.form(on_submit=submit):
            page.text_input("Name", validate=ui.validators.required(), key="name")
            page.text_input("Email", validate=ui.validators.email(), key="email")
            page.submit_button("Sign up", key="go")
        if page.state.get("done"):
            page.text("Done")

    return app


def make_session(app: ui.App) -> Session:
    store = SessionStore()
    session = store.create("/")
    app.render(session)
    return session


def find(tree_: dict[str, Any], element_id: str) -> dict[str, Any]:
    stack = list(tree_["children"])
    while stack:
        current = stack.pop()
        if current["id"] == element_id:
            return current
        stack.extend(current.get("children", []))
    raise AssertionError(f"node {element_id} not in tree")


def test_change_before_any_submit_produces_no_validation_error() -> None:
    app = make_form_app()
    session = make_session(app)
    # Blank a required field and enter an invalid email — with no
    # submit attempt yet, NEITHER change may produce an error.
    tree_ = dispatch_event(app, session, EventMessage("key-name", "change", ""))
    assert "error" not in find(tree_, "key-name")["props"]
    tree_ = dispatch_event(app, session, EventMessage("key-email", "change", "not-an-email"))
    assert "error" not in find(tree_, "key-email")["props"]
    assert session.form_errors == {}
    assert session.validated_fields == set()
    assert session.submitted_forms == set()


def test_change_after_failed_submit_revalidates_both_ways() -> None:
    app = make_form_app()
    session = make_session(app)
    dispatch_event(
        app,
        session,
        EventMessage("key-go", "submit", values={"key-name": "", "key-email": "nope"}),
    )
    assert session.form_errors["key-name"] == "This field is required"
    assert "key-name" in session.validated_fields

    # Fixing the field on change clears its error.
    tree_ = dispatch_event(app, session, EventMessage("key-name", "change", "Ada"))
    assert "error" not in find(tree_, "key-name")["props"]
    assert "key-name" not in session.form_errors
    # The untouched field keeps its submit error.
    assert find(tree_, "key-email")["props"]["error"] == "Enter a valid email address"

    # Breaking the fixed field again on change re-adds its error.
    tree_ = dispatch_event(app, session, EventMessage("key-name", "change", ""))
    assert find(tree_, "key-name")["props"]["error"] == "This field is required"


def test_change_after_successful_submit_also_revalidates() -> None:
    """A submit attempt (pass or fail) opens the gate for its fields."""
    app = make_form_app()
    session = make_session(app)
    dispatch_event(
        app,
        session,
        EventMessage(
            "key-go", "submit", values={"key-name": "Ada", "key-email": "ada@example.com"}
        ),
    )
    assert session.form_errors == {}
    tree_ = dispatch_event(app, session, EventMessage("key-name", "change", ""))
    assert find(tree_, "key-name")["props"]["error"] == "This field is required"
