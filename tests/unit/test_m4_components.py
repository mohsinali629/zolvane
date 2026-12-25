"""Unit tests: M4 components — radio group, switch, menu (ADR 0018).

Tree shape, option/item validation, change coercion (including
disabled-option and disabled-field rejection), form integration
(submit collection values, validators, error attachment, keyed-form
key derivation), and menu-item dispatch safety (rendered-tree check,
disabled items/menus register no handler). Browser keyboard
behaviour is covered by ``frontend/src/m4-components.test.tsx``.
"""

from typing import Any

import pytest

import zolvane as ui
from zolvane.server import DispatchError, EventMessage, dispatch_event
from zolvane.session import Session


def make_session(app: ui.App) -> Session:
    session = Session(session_id="test-session", path="/")
    app.render(session)
    return session


def walk(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for node in nodes:
        found.append(node)
        found.extend(walk(node.get("children", [])))
    return found


def find(tree: dict[str, Any], element_id: str) -> dict[str, Any]:
    for node in walk(tree["children"]):
        if node["id"] == element_id:
            return node
    raise AssertionError(f"node {element_id} not in tree")


# -- radio group: tree & validation --------------------------------------------


def test_radio_group_tree_and_defaults() -> None:
    app = ui.App(title="Radio")

    @app.page("/")
    def home(page: ui.Page) -> None:
        plan = page.radio_group(
            "Plan",
            ["Free", {"value": "pro", "label": "Pro"}, {"value": "ent", "disabled": True}],
            key="plan",
            help="You can change this later.",
        )
        page.text(plan)

    session = make_session(app)
    tree = app.render(session)
    node = find(tree, "key-plan")
    assert node["type"] == "radio_group"
    assert node["props"]["value"] == "Free"  # first enabled option
    assert node["props"]["options"] == [
        {"label": "Free", "value": "Free"},
        {"label": "Pro", "value": "pro"},
        {"label": "ent", "value": "ent", "disabled": True},
    ]
    assert node["props"]["help"] == "You can change this later."


def test_radio_group_default_skips_disabled_and_value_validated() -> None:
    page = ui.Page(Session(session_id="s", path="/"))
    assert page.radio_group("Pick", [{"value": "a", "disabled": True}, "b"], key="pick") == "b"
    with pytest.raises(ValueError, match="not one of the options"):
        page.radio_group("Pick", ["a"], value="zzz", key="pick2")
    with pytest.raises(ValueError, match="non-empty list"):
        page.radio_group("Pick", [], key="pick3")
    with pytest.raises(ValueError, match="must be unique"):
        page.radio_group("Pick", ["a", {"value": "a", "label": "Again"}], key="pick4")
    with pytest.raises(TypeError, match="strings or mappings"):
        page.radio_group("Pick", [42], key="pick5")  # type: ignore[list-item]
    with pytest.raises(ValueError, match="at least one enabled"):
        page.radio_group("Pick", [{"value": "a", "disabled": True}], key="pick6")


def test_radio_group_change_dispatch_and_rejections() -> None:
    app = ui.App(title="Radio")
    changes: list[str] = []

    @app.page("/")
    def home(page: ui.Page) -> None:
        plan = page.radio_group(
            "Plan",
            ["Free", "Pro", {"value": "ent", "disabled": True}],
            key="plan",
            on_change=lambda: changes.append(plan),
        )
        page.text(plan)

    session = make_session(app)
    tree = dispatch_event(app, session, EventMessage("key-plan", "change", "Pro"))
    assert find(tree, "key-plan")["props"]["value"] == "Pro"
    assert changes == ["Pro"]
    with pytest.raises(DispatchError, match="not an option"):
        dispatch_event(app, session, EventMessage("key-plan", "change", "Pluto"))
    with pytest.raises(DispatchError, match="disabled option"):
        dispatch_event(app, session, EventMessage("key-plan", "change", "ent"))
    # Rejected changes leave the stored value untouched.
    assert session.inputs["key-plan"] == "Pro"


def test_radio_group_stored_value_falling_out_of_options_resets() -> None:
    app = ui.App(title="Radio")
    options = {"list": ["Free", "Pro"]}

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.radio_group("Plan", options["list"], key="plan")

    session = make_session(app)
    dispatch_event(app, session, EventMessage("key-plan", "change", "Pro"))
    options["list"] = ["Free", "Team"]
    tree = app.render(session)
    assert find(tree, "key-plan")["props"]["value"] == "Free"
    assert session.inputs["key-plan"] == "Free"  # reset is permanent


def test_radio_group_disabled_rejects_change() -> None:
    app = ui.App(title="Radio")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.radio_group("Plan", ["Free", "Pro"], key="plan", disabled=True)

    session = make_session(app)
    tree = app.render(session)
    assert find(tree, "key-plan")["props"]["disabled"] is True
    with pytest.raises(DispatchError, match="disabled"):
        dispatch_event(app, session, EventMessage("key-plan", "change", "Pro"))


# -- switch ----------------------------------------------------------------------


def test_switch_tree_change_and_rejections() -> None:
    app = ui.App(title="Switch")
    changes: list[bool] = []

    @app.page("/")
    def home(page: ui.Page) -> None:
        notify = page.switch(
            "Notifications", value=True, key="notify", on_change=lambda: changes.append(notify)
        )
        page.text(str(notify))

    session = make_session(app)
    tree = app.render(session)
    node = find(tree, "key-notify")
    assert node["type"] == "switch"
    assert node["props"] == {"label": "Notifications", "value": True}
    tree = dispatch_event(app, session, EventMessage("key-notify", "change", "false"))
    assert find(tree, "key-notify")["props"]["value"] is False
    assert changes == [False]
    with pytest.raises(DispatchError, match="'true' or 'false'"):
        dispatch_event(app, session, EventMessage("key-notify", "change", "yes"))


def test_switch_disabled_rejects_change() -> None:
    app = ui.App(title="Switch")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.switch("Notifications", key="notify", disabled=True, help="Locked by admin.")

    session = make_session(app)
    node = find(app.render(session), "key-notify")
    assert node["props"]["disabled"] is True
    assert node["props"]["help"] == "Locked by admin."
    with pytest.raises(DispatchError, match="disabled"):
        dispatch_event(app, session, EventMessage("key-notify", "change", "true"))


# -- form integration -------------------------------------------------------------


def test_radio_and_switch_are_form_fields() -> None:
    app = ui.App(title="Form")
    submitted: list[tuple[str, bool]] = []

    @app.page("/")
    def home(page: ui.Page) -> None:
        def save() -> None:
            submitted.append((plan, notify))

        with page.form(on_submit=save):
            plan = page.radio_group(
                "Plan",
                ["Free", "Pro"],
                key="plan",
                validate=lambda v: None if v == "Pro" else "Pro plan required",
            )
            notify = page.switch("Notifications", key="notify")
            page.submit_button("Save", key="go")

    session = make_session(app)
    # Failing validator: error attaches to the radio group, no submit.
    tree = dispatch_event(
        app,
        session,
        EventMessage("key-go", "submit", values={"key-plan": "Free", "key-notify": "true"}),
    )
    assert submitted == []
    assert find(tree, "key-plan")["props"]["error"] == "Pro plan required"
    # Passing values reach on_submit through the closure.
    dispatch_event(
        app,
        session,
        EventMessage("key-go", "submit", values={"key-plan": "Pro", "key-notify": "false"}),
    )
    assert submitted == [("Pro", False)]


def test_switch_validator_error_attaches() -> None:
    app = ui.App(title="Form")

    @app.page("/")
    def home(page: ui.Page) -> None:
        with page.form(on_submit=lambda: None):
            page.switch(
                "Accept terms",
                key="terms",
                validate=lambda v: None if v else "You must accept",
            )
            page.submit_button("Save", key="go")

    session = make_session(app)
    tree = dispatch_event(
        app, session, EventMessage("key-go", "submit", values={"key-terms": "false"})
    )
    assert find(tree, "key-terms")["props"]["error"] == "You must accept"


def test_keyed_form_derives_radio_and_switch_keys() -> None:
    app = ui.App(title="Form")

    @app.page("/")
    def home(page: ui.Page) -> None:
        with page.key_scope("p1"):  # noqa: SIM117 - scope wraps the form
            with page.form(on_submit=lambda: None, key="edit"):
                page.radio_group("Plan tier", ["Free", "Pro"])
                page.switch("Email alerts")
                page.submit_button("Save")

    session = make_session(app)
    tree = app.render(session)
    assert find(tree, "key-p1--edit--plan-tier")["type"] == "radio_group"
    assert find(tree, "key-p1--edit--email-alerts")["type"] == "switch"


# -- menu -------------------------------------------------------------------------


def test_menu_tree_items_and_dispatch() -> None:
    app = ui.App(title="Menu")
    calls: list[str] = []

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.menu(
            "Actions",
            [
                ("Rename", lambda: calls.append("rename")),
                {"label": "Delete", "on_click": lambda: calls.append("delete"), "danger": True},
                {"label": "Archive", "on_click": lambda: calls.append("archive"), "disabled": True},
            ],
            key="actions",
        )

    session = make_session(app)
    tree = app.render(session)
    menu = find(tree, "key-actions")
    assert menu["type"] == "menu"
    assert menu["props"] == {"label": "Actions"}
    items = menu["children"]
    assert [item["id"] for item in items] == [
        "key-actions-item-0",
        "key-actions-item-1",
        "key-actions-item-2",
    ]
    assert items[1]["props"] == {"label": "Delete", "danger": True}
    assert items[2]["props"] == {"label": "Archive", "disabled": True}

    dispatch_event(app, session, EventMessage("key-actions-item-0", "click"))
    dispatch_event(app, session, EventMessage("key-actions-item-1", "click"))
    assert calls == ["rename", "delete"]
    # Disabled item and the menu button itself have no handler.
    with pytest.raises(DispatchError, match="does not accept 'click'"):
        dispatch_event(app, session, EventMessage("key-actions-item-2", "click"))
    with pytest.raises(DispatchError, match="does not accept 'click'"):
        dispatch_event(app, session, EventMessage("key-actions", "click"))
    assert calls == ["rename", "delete"]


def test_menu_async_item_handler() -> None:
    app = ui.App(title="Menu")
    calls: list[str] = []

    async def rename() -> None:
        calls.append("rename")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.menu("Actions", [("Rename", rename)], key="actions")

    session = make_session(app)
    dispatch_event(app, session, EventMessage("key-actions-item-0", "click"))
    assert calls == ["rename"]


def test_disabled_menu_registers_no_item_handlers() -> None:
    app = ui.App(title="Menu")
    calls: list[str] = []

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.menu(
            "Actions", [("Rename", lambda: calls.append("rename"))], key="actions", disabled=True
        )

    session = make_session(app)
    assert find(app.render(session), "key-actions")["props"]["disabled"] is True
    with pytest.raises(DispatchError, match="does not accept 'click'"):
        dispatch_event(app, session, EventMessage("key-actions-item-0", "click"))
    assert calls == []


def test_menu_inside_closed_modal_cannot_be_dispatched() -> None:
    """Rendered-tree check covers menu items (sink-built = invisible)."""
    app = ui.App(title="Menu")
    calls: list[str] = []

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.button("Open", key="open", on_click=lambda: page.open_modal("m"))
        with page.modal("m", "Dialog"):
            page.menu("Actions", [("Rename", lambda: calls.append("rename"))], key="actions")

    session = make_session(app)
    with pytest.raises(DispatchError, match="not in the current tree"):
        dispatch_event(app, session, EventMessage("key-actions-item-0", "click"))
    assert calls == []
    # Once the modal is open the same item dispatches normally.
    dispatch_event(app, session, EventMessage("key-open", "click"))
    dispatch_event(app, session, EventMessage("key-actions-item-0", "click"))
    assert calls == ["rename"]


def test_menu_validation() -> None:
    page = ui.Page(Session(session_id="s", path="/"))
    with pytest.raises(ValueError, match="non-empty list"):
        page.menu("Actions", [])
    with pytest.raises(TypeError, match="must be callable"):
        page.menu("Actions", [("Rename", "nope")])  # type: ignore[list-item]
    with pytest.raises(ValueError, match="variant"):
        page.menu("Actions", [("Rename", lambda: None)], variant="ghost")

    def gen() -> Any:
        yield "chunk"

    with pytest.raises(ValueError, match="generator"):
        page.menu("Actions", [("Stream", gen)])


def test_menu_item_derived_key_collision_raises() -> None:
    app = ui.App(title="Menu")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.menu("Actions", [("Rename", lambda: None)], key="actions")
        page.button("Other", key="actions-item-0", on_click=lambda: None)

    with pytest.raises(ValueError, match="duplicate key 'actions-item-0'"):
        make_session(app)
