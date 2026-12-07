"""Unit tests: Phase 9 ``Page.select()`` robustness.

``select()`` used to pre-read the stored value through a duplicated
id derivation (``_peek_id``) and mutate ``session.inputs`` during
render to reset a value that had fallen out of the current options.
Phase 9 routes the reset through ``_add_input``'s ``sanitize`` hook,
which works on the element's real allocated id. These tests pin the
user-visible behaviour either way — it must not change:

* a chosen value persists across re-renders;
* a ``key=``-ed select keeps its value when conditional elements are
  inserted before it (positional ids shift; keys do not);
* when the options change so the stored value is no longer valid,
  the select falls back to its default, the reset is written back to
  the session (so it is permanent, not re-derived every render), and
  the rendered node's value agrees.
"""

from typing import Any

import zolvane as ui
from zolvane.server import EventMessage, dispatch_event
from zolvane.session import Session


def make_session(path: str = "/") -> Session:
    return Session(session_id="test-session", path=path)


def select_node(tree: dict[str, Any]) -> dict[str, Any]:
    for node in tree["children"]:
        if node["type"] == "select":
            return node
    raise AssertionError("no select node in tree")


def test_select_value_persists_across_rerenders() -> None:
    seen: dict[str, Any] = {}
    app = ui.App(title="Pick")

    @app.page("/")
    def home(page: ui.Page) -> None:
        seen["planet"] = page.select("Planet", ["Earth", "Mars"])

    session = make_session()
    tree = app.render(session)
    assert seen["planet"] == "Earth"
    dispatch_event(app, session, EventMessage(select_node(tree)["id"], "change", "Mars"))
    tree = app.render(session)
    assert seen["planet"] == "Mars"
    assert select_node(tree)["props"]["value"] == "Mars"


def test_keyed_select_survives_conditional_insertion_before_it() -> None:
    seen: dict[str, Any] = {}
    flags = {"extra": False}
    app = ui.App(title="Pick")

    @app.page("/")
    def home(page: ui.Page) -> None:
        if flags["extra"]:
            page.text_input("Extra")
        seen["planet"] = page.select("Planet", ["Earth", "Mars"], key="planet")

    session = make_session()
    tree = app.render(session)
    assert select_node(tree)["id"] == "key-planet"
    dispatch_event(app, session, EventMessage("key-planet", "change", "Mars"))
    flags["extra"] = True
    tree = app.render(session)
    assert seen["planet"] == "Mars"
    assert select_node(tree)["props"]["value"] == "Mars"


def test_stale_value_resets_to_default_and_the_reset_is_permanent() -> None:
    seen: dict[str, Any] = {}
    options = {"current": ["a", "b"]}
    app = ui.App(title="Pick")

    @app.page("/")
    def home(page: ui.Page) -> None:
        seen["choice"] = page.select("Choice", options["current"], key="choice")

    session = make_session()
    tree = app.render(session)
    dispatch_event(app, session, EventMessage("key-choice", "change", "b"))
    app.render(session)
    assert seen["choice"] == "b"

    # The options change underneath the stored value: "b" is no
    # longer offered, so the select falls back to the new default —
    # in the return value, in the rendered tree, AND in the stored
    # session value (the reset is written back, not re-derived).
    options["current"] = ["c", "d"]
    tree = app.render(session)
    assert seen["choice"] == "c"
    assert select_node(tree)["props"]["value"] == "c"
    assert session.inputs["key-choice"] == "c"

    # Permanence: if the original options come back, the pre-reset
    # value "b" does NOT resurrect — the reset replaced the stored
    # value, so the select now holds "c", which is itself invalid
    # under ["a", "b"] and resets to that list's default, "a".
    options["current"] = ["a", "b"]
    app.render(session)
    assert seen["choice"] == "a"
    assert session.inputs["key-choice"] == "a"
