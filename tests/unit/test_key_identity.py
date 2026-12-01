"""Unit tests: ``key=`` element identity (Phase 3, the ADR 0005 remedy).

Headline property: a keyed element's id is derived from its key, so
conditional elements elsewhere in the builder cannot shift its identity,
its handler binding, or its stored input value. The same scenario
*without* a key documents the positional behaviour it remedies.
"""

from typing import Any

import pytest

import zolvane as ui
from zolvane.server import DispatchError, EventMessage, dispatch_event
from zolvane.session import Session


def make_session() -> Session:
    return Session(session_id="test-session", path="/")


def build_conditional_app(keyed: bool, seen: dict[str, Any]) -> ui.App:
    """A page whose builder conditionally emits a text node *before* a
    Save button — the exact scenario that breaks positional identity."""
    app = ui.App(title="Keys")

    @app.page("/")
    def home(page: ui.Page) -> None:
        if page.state.get("extra"):
            page.text("an extra element appears")
        seen["name"] = page.text_input("Name", value="", key="name" if keyed else None)

        def save() -> None:
            page.state["saved"] = page.state.get("saved", 0) + 1

        if keyed:
            page.button("Save", on_click=save, key="save")
        else:
            page.button("Save", on_click=save)

    return app


def node_of(tree: dict[str, Any], node_type: str) -> dict[str, Any]:
    return next(node for node in tree["children"] if node["type"] == node_type)


def test_keyed_id_is_derived_from_key() -> None:
    seen: dict[str, Any] = {}
    app = build_conditional_app(keyed=True, seen=seen)
    tree = app.render(make_session())
    assert node_of(tree, "button")["id"] == "key-save"
    assert node_of(tree, "text_input")["id"] == "key-name"


def test_keyed_button_keeps_identity_and_handler_when_elements_shift() -> None:
    """HEADLINE: insert a conditional element before a keyed button; the
    button's event must still fire *its* handler."""
    seen: dict[str, Any] = {}
    app = build_conditional_app(keyed=True, seen=seen)
    session = make_session()
    tree = app.render(session)
    button_id = node_of(tree, "button")["id"]
    assert button_id == "key-save"

    # The conditional element appears on the next render.
    session.state["extra"] = True
    tree = app.render(session)
    assert [node["type"] for node in tree["children"]] == ["text", "text_input", "button"]
    assert node_of(tree, "button")["id"] == "key-save"  # identity did not move

    dispatch_event(app, session, EventMessage("key-save", "click"))
    assert session.state["saved"] == 1  # its own handler fired


def test_keyed_input_keeps_value_when_elements_shift() -> None:
    seen: dict[str, Any] = {}
    app = build_conditional_app(keyed=True, seen=seen)
    session = make_session()
    app.render(session)
    dispatch_event(app, session, EventMessage("key-name", "change", "Ada"))
    assert seen["name"] == "Ada"
    session.state["extra"] = True
    app.render(session)
    assert seen["name"] == "Ada"  # value still bound to the keyed input


def test_positional_identity_shifts_without_key() -> None:
    """The documented v1 behaviour (ADR 0005 (c)): without ``key=``, a
    conditional element shifts the button's id, and an event addressed to
    the old id no longer reaches the button."""
    seen: dict[str, Any] = {}
    app = build_conditional_app(keyed=False, seen=seen)
    session = make_session()
    tree = app.render(session)
    old_button_id = node_of(tree, "button")["id"]
    assert old_button_id == "el-1"  # text_input is el-0

    session.state["extra"] = True
    tree = app.render(session)
    assert node_of(tree, "button")["id"] == "el-2"  # shifted by the new text node
    # The old id now belongs to the (non-interactive) text node: dispatch
    # to it is an error, and the Save handler never ran.
    with pytest.raises(DispatchError):
        dispatch_event(app, session, EventMessage(old_button_id, "click"))
    assert "saved" not in session.state


def test_keyed_elements_do_not_consume_positional_ids() -> None:
    app = ui.App(title="Mix")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.text("a")
        page.button("Keyed", on_click=lambda: None, key="k")
        page.text("b")

    tree = app.render(make_session())
    assert [node["id"] for node in tree["children"]] == ["el-0", "key-k", "el-1"]


def test_duplicate_key_in_one_render_raises() -> None:
    app = ui.App(title="Dup")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.button("One", on_click=lambda: None, key="same")
        page.button("Two", on_click=lambda: None, key="same")

    with pytest.raises(ValueError, match="duplicate key"):
        app.render(make_session())


@pytest.mark.parametrize("bad_key", ["", "has space", "dot.name", "-leading"])
def test_invalid_keys_raise(bad_key: str) -> None:
    app = ui.App(title="Bad")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.button("B", on_click=lambda: None, key=bad_key)

    with pytest.raises(ValueError):
        app.render(make_session())
