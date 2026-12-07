"""Regression tests for the Phase 3 independent-review fixes:

1. Toggling a modal must not shift positional element ids or migrate
   stored input values between inputs.
2. Non-finite numbers (nan/inf/overflowing literals) are rejected as
   change values and never stored — the tree stays strict-JSON safe.
3. Change events targeting a disabled input are rejected server-side.
4. ``table()`` rejects mixed dict/list rows and pads ragged list rows.
5. ``page.toast()`` caps the queued effects per session.
"""

import json
from typing import Any

import pytest

import zolvane as ui
from zolvane.app import MAX_QUEUED_TOASTS
from zolvane.server import DispatchError, EventMessage, dispatch_event
from zolvane.session import Session


def make_session(path: str = "/") -> Session:
    return Session(session_id="test-session", path=path)


def walk(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for node in nodes:
        found.append(node)
        found.extend(walk(node.get("children", [])))
    return found


def inputs_by_label(tree: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        node["props"]["label"]: node
        for node in walk(tree["children"])
        if node["type"] == "text_input"
    }


# -- 1. modal toggling keeps ids and values ------------------------------------


def build_probe_app(seen: dict[str, Any]) -> ui.App:
    app = ui.App(title="Probe")

    @app.page("/")
    def home(page: ui.Page) -> None:
        seen["before"] = page.text_input("Before", value="")
        page.button("Open", on_click=lambda: page.open_modal("m"))
        with page.modal("m", "Dialog"):
            seen["inside"] = page.text_input("Inside", value="")
        seen["after"] = page.text_input("After", value="")

    return app


def test_modal_toggle_keeps_input_ids_and_values() -> None:
    seen: dict[str, Any] = {}
    app = build_probe_app(seen)
    session = make_session()
    tree = app.render(session)

    # While closed, the modal renders nothing — but the sink-built Inside
    # input is registered, so its id is discoverable from the registry.
    # The registry preserves builder call order: Before, Inside, After.
    assert [node["type"] for node in tree["children"]] == ["text_input", "button", "text_input"]
    input_ids = [eid for eid, kind in session.elements.items() if kind == "text_input"]
    before_id, inside_id, after_id = input_ids
    assert seen == {"before": "", "inside": "", "after": ""}

    # Store a distinct value in each input. Before/After are rendered
    # while the modal is closed, so their values are set now. Inside is
    # sink-built while closed — and since Phase 8 (dispatch is limited
    # to the rendered tree), its value can only be set once the modal
    # is open. That ordering is the point of this test's property, not
    # a weakening of it: what matters is that no value migrates when
    # the modal toggles, whenever it was stored.
    dispatch_event(app, session, EventMessage(before_id, "change", "before-value"))
    dispatch_event(app, session, EventMessage(after_id, "change", "after-value"))

    # Open the modal, then store the Inside input's value.
    button_id = next(eid for eid, kind in session.elements.items() if kind == "button")
    dispatch_event(app, session, EventMessage(button_id, "click"))
    tree = dispatch_event(app, session, EventMessage(inside_id, "change", "inside-value"))
    assert seen == {
        "before": "before-value",
        "inside": "inside-value",
        "after": "after-value",
    }

    # With the modal open: every input keeps its id and shows its own value.
    by_label = inputs_by_label(tree)
    assert by_label["Before"]["id"] == before_id
    assert by_label["Before"]["props"]["value"] == "before-value"
    assert by_label["Inside"]["id"] == inside_id
    assert by_label["Inside"]["props"]["value"] == "inside-value"
    assert by_label["After"]["id"] == after_id
    assert by_label["After"]["props"]["value"] == "after-value"
    assert seen == {
        "before": "before-value",
        "inside": "inside-value",
        "after": "after-value",
    }

    # Close it again: ids and values are still exactly the same.
    modal_id = next(eid for eid, kind in session.elements.items() if kind == "modal")
    tree = dispatch_event(app, session, EventMessage(modal_id, "close"))
    by_label = inputs_by_label(tree)
    assert by_label["Before"]["id"] == before_id
    assert by_label["Before"]["props"]["value"] == "before-value"
    assert by_label["After"]["id"] == after_id
    assert by_label["After"]["props"]["value"] == "after-value"
    assert seen["inside"] == "inside-value"
    assert session.inputs == {
        before_id: "before-value",
        inside_id: "inside-value",
        after_id: "after-value",
    }


# -- 2. non-finite numbers -------------------------------------------------------

NON_FINITE = ["nan", "NaN", "inf", "-inf", "Infinity", "1e999", "9" * 400]


def build_number_app(seen: dict[str, Any]) -> ui.App:
    app = ui.App(title="Numbers")

    @app.page("/")
    def home(page: ui.Page) -> None:
        seen["age"] = page.number_input("Age", value=36)
        seen["level"] = page.slider("Level", min=0, max=10, value=5)

    return app


@pytest.mark.parametrize("raw", NON_FINITE)
def test_non_finite_number_input_values_are_rejected(raw: str) -> None:
    seen: dict[str, Any] = {}
    app = build_number_app(seen)
    session = make_session()
    tree = app.render(session)
    age_id = next(node["id"] for node in tree["children"] if node["type"] == "number_input")

    with pytest.raises(DispatchError):
        dispatch_event(app, session, EventMessage(age_id, "change", raw))
    assert seen["age"] == 36  # builder still sees the old value
    assert session.inputs.get(age_id, 36) == 36  # nothing poisoned stored
    # The session tree must remain strict-JSON serialisable.
    json.dumps(session.tree, allow_nan=False)


@pytest.mark.parametrize("raw", NON_FINITE)
def test_non_finite_slider_values_are_rejected(raw: str) -> None:
    seen: dict[str, Any] = {}
    app = build_number_app(seen)
    session = make_session()
    tree = app.render(session)
    slider_id = next(node["id"] for node in tree["children"] if node["type"] == "slider")

    with pytest.raises(DispatchError):
        dispatch_event(app, session, EventMessage(slider_id, "change", raw))
    assert seen["level"] == 5
    assert session.inputs.get(slider_id, 5) == 5  # "nan" must not be stored
    json.dumps(session.tree, allow_nan=False)


def test_finite_numbers_still_accepted() -> None:
    seen: dict[str, Any] = {}
    app = build_number_app(seen)
    session = make_session()
    tree = app.render(session)
    age_id = next(node["id"] for node in tree["children"] if node["type"] == "number_input")
    dispatch_event(app, session, EventMessage(age_id, "change", "1e3"))
    assert seen["age"] == 1000.0
    dispatch_event(app, session, EventMessage(age_id, "change", "-42"))
    assert seen["age"] == -42


# -- 3. disabled inputs enforced server-side --------------------------------------


def test_change_to_disabled_text_input_is_rejected() -> None:
    seen: dict[str, Any] = {}
    app = ui.App(title="Disabled")

    @app.page("/")
    def home(page: ui.Page) -> None:
        seen["locked"] = page.text_input("Locked", value="original", disabled=True)
        seen["free"] = page.text_input("Free", value="")

    session = make_session()
    tree = app.render(session)
    locked = next(node for node in tree["children"] if node["props"]["label"] == "Locked")
    assert session.input_specs[locked["id"]]["disabled"] is True

    with pytest.raises(DispatchError):
        dispatch_event(app, session, EventMessage(locked["id"], "change", "crafted"))
    assert locked["id"] not in session.inputs  # stored value unchanged
    app.render(session)
    assert seen["locked"] == "original"

    # The enabled input next to it still accepts changes.
    free = next(node for node in tree["children"] if node["props"]["label"] == "Free")
    dispatch_event(app, session, EventMessage(free["id"], "change", "typed"))
    assert seen["free"] == "typed"


# -- 4. table row kinds -------------------------------------------------------------


def test_table_mixed_row_types_raise() -> None:
    app = ui.App(title="Mixed")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.table([{"A": 1}, [2]])  # type: ignore[list-item]

    with pytest.raises(ValueError, match="must not mix"):
        app.render(make_session())

    @app.page("/other")
    def other(page: ui.Page) -> None:
        page.table([[1], {"A": 2}])  # type: ignore[list-item]

    with pytest.raises(ValueError, match="must not mix"):
        app.render(make_session(path="/other"))


def test_table_ragged_list_rows_are_padded() -> None:
    app = ui.App(title="Ragged")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.table([[1, 2, 3], [4], []])
        page.table([[1]], columns=["A", "B", "C"])

    session = make_session()
    tree = app.render(session)
    ragged, wide_header = tree["children"]
    assert ragged["props"]["rows"] == [[1, 2, 3], [4, "", ""], ["", "", ""]]
    assert wide_header["props"] == {"columns": ["A", "B", "C"], "rows": [[1, "", ""]]}


# -- 5. toast effects cap -------------------------------------------------------------


def test_toast_effects_are_capped() -> None:
    app = ui.App(title="Spam")

    @app.page("/")
    def home(page: ui.Page) -> None:
        def spam() -> None:
            for index in range(100):
                page.toast(f"toast {index}")

        page.button("Spam", on_click=spam)

    session = make_session()
    tree = app.render(session)
    button_id = tree["children"][0]["id"]
    dispatch_event(app, session, EventMessage(button_id, "click"))
    drained = session.drain_effects()
    assert len(drained) == MAX_QUEUED_TOASTS == 20
    assert drained[0]["message"] == "toast 0"  # the first ones are kept
    assert drained[-1]["message"] == "toast 19"
    assert session.drain_effects() == []
