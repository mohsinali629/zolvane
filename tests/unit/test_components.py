"""Unit tests: Phase 3 components — containers, display, inputs, modal,
toast effects, styling hooks, validation."""

from typing import Any

import pytest

import zolvane as ui
from zolvane.server import DispatchError, EventMessage, dispatch_event
from zolvane.session import Session


def make_session(path: str = "/") -> Session:
    return Session(session_id="test-session", path=path)


def render(app: ui.App, session: Session | None = None) -> tuple[Session, dict[str, Any]]:
    session = session or make_session()
    return session, app.render(session)


def walk(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for node in nodes:
        found.append(node)
        found.extend(walk(node.get("children", [])))
    return found


def types(tree: dict[str, Any]) -> list[str]:
    return [node["type"] for node in walk(tree["children"])]


# -- containers ---------------------------------------------------------------


def test_row_column_card_grid_nesting() -> None:
    app = ui.App(title="Layout")

    @app.page("/")
    def home(page: ui.Page) -> None:
        with page.row():
            page.text("left")
            with page.card(title="Inner"):
                page.text("inside card")
        with page.grid(columns=3):
            page.text("a")
            page.text("b")
        with page.column():
            page.text("stacked")

    _session, tree = render(app)
    row, grid, column = tree["children"]
    assert row["type"] == "row" and set(row) == {"type", "id", "props", "children"}
    assert [child["type"] for child in row["children"]] == ["text", "card"]
    card = row["children"][1]
    assert card["props"] == {"title": "Inner"}
    assert [child["props"]["text"] for child in card["children"]] == ["inside card"]
    assert grid["props"] == {"columns": 3}
    assert [child["props"]["text"] for child in grid["children"]] == ["a", "b"]
    assert column["children"][0]["props"]["text"] == "stacked"


def test_grid_columns_validation() -> None:
    app = ui.App(title="Bad")

    @app.page("/")
    def home(page: ui.Page) -> None:
        with page.grid(columns=9):
            page.text("x")

    with pytest.raises(ValueError):
        app.render(make_session())


def test_heading_levels() -> None:
    app = ui.App(title="H")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.heading("One")
        page.heading("Two", level=2)
        page.heading("Three", level=3)

    _session, tree = render(app)
    first, second, third = tree["children"]
    # Level 1 (the v1 default) adds nothing to props.
    assert first["props"] == {"text": "One"}
    assert second["props"] == {"text": "Two", "level": 2}
    assert third["props"] == {"text": "Three", "level": 3}
    with pytest.raises(ValueError):
        page_level_four(app)


def page_level_four(app: ui.App) -> None:
    @app.page("/four")
    def four(page: ui.Page) -> None:
        page.heading("Four", level=4)

    app.render(make_session(path="/four"))


# -- display --------------------------------------------------------------------


def test_display_elements() -> None:
    app = ui.App(title="Display")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.badge("new")
        page.badge("ok", variant="success")
        page.divider()
        page.metric("Revenue", 1200, delta="+4%")
        page.progress(25, max=50)
        page.spinner()

    _session, tree = render(app)
    assert types(tree) == ["badge", "badge", "divider", "metric", "progress", "spinner"]
    badge, ok_badge, _divider, metric, progress, spinner = walk(tree["children"])
    assert badge["props"] == {"text": "new"}  # default variant omitted
    assert ok_badge["props"] == {"text": "ok", "variant": "success"}
    assert metric["props"] == {"label": "Revenue", "value": 1200, "delta": "+4%"}
    assert progress["props"] == {"value": 25, "max": 50}
    assert spinner["props"] == {"label": "Loading…"}


def test_progress_clamps_and_validates() -> None:
    app = ui.App(title="P")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.progress(250)

    _session, tree = render(app)
    assert tree["children"][0]["props"] == {"value": 100, "max": 100}


def test_table_from_dicts_and_lists() -> None:
    app = ui.App(title="T")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.table([{"Name": "Ada", "Age": 36}, {"Name": "Bo", "Age": 4}])
        page.table([[1, 2], [3, 4]], columns=["A", "B"])
        page.table([[5, 6]])

    _session, tree = render(app)
    dicts, lists, bare = tree["children"]
    assert dicts["props"]["columns"] == ["Name", "Age"]
    assert dicts["props"]["rows"] == [["Ada", 36], ["Bo", 4]]
    assert lists["props"] == {"columns": ["A", "B"], "rows": [[1, 2], [3, 4]]}
    assert bare["props"] == {"columns": [], "rows": [[5, 6]]}


def test_image_alt_is_required() -> None:
    app = ui.App(title="Img")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.image("/logo.png", alt="Logo")
        page.image("/deco.png", alt="")  # decorative: explicit empty alt

    _session, tree = render(app)
    assert tree["children"][0]["props"] == {"src": "/logo.png", "alt": "Logo"}
    assert tree["children"][1]["props"]["alt"] == ""

    @app.page("/bad")
    def bad(page: ui.Page) -> None:
        page.image("/logo.png")  # type: ignore[call-arg]

    with pytest.raises(TypeError):
        app.render(make_session(path="/bad"))


# -- styling hooks -----------------------------------------------------------------


def test_classes_and_style_serialisation() -> None:
    app = ui.App(title="S")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.text("styled", classes="lead big", style={"margin-top": "2rem", "opacity": 0.5})
        page.text("plain")

    _session, tree = render(app)
    styled, plain = tree["children"]
    assert styled["props"]["classes"] == "lead big"
    assert styled["props"]["style"] == {"margin-top": "2rem", "opacity": "0.5"}
    assert plain["props"] == {"text": "plain"}  # hooks omitted when unused


def test_button_variants_and_disabled() -> None:
    app = ui.App(title="B")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.button("Go", on_click=lambda: None)
        page.button("Alt", on_click=lambda: None, variant="secondary")
        page.button("Del", on_click=lambda: None, variant="danger")
        page.button("Off", on_click=lambda: None, disabled=True)

    session, tree = render(app)
    go, alt, dele, off = tree["children"]
    assert go["props"] == {"label": "Go"}
    assert alt["props"] == {"label": "Alt", "variant": "secondary"}
    assert dele["props"] == {"label": "Del", "variant": "danger"}
    assert off["props"] == {"label": "Off", "disabled": True}
    # A disabled button registers no click handler.
    assert off["id"] not in session.handlers
    assert session.elements.get(off["id"]) is None


# -- inputs ---------------------------------------------------------------------------


def build_inputs_app(seen: dict[str, Any]) -> ui.App:
    app = ui.App(title="Inputs")

    @app.page("/")
    def home(page: ui.Page) -> None:
        seen["name"] = page.text_input("Name", value="anon", placeholder="type here")
        seen["bio"] = page.textarea("Bio", value="hi")
        seen["age"] = page.number_input("Age", value=36)
        seen["planet"] = page.select("Planet", ["Earth", "Mars"])
        seen["sub"] = page.checkbox("Subscribe", value=True)
        seen["level"] = page.slider("Level", min=0, max=10)

    return app


def test_input_defaults_and_props() -> None:
    seen: dict[str, Any] = {}
    session, tree = render(build_inputs_app(seen))
    assert seen == {
        "name": "anon",
        "bio": "hi",
        "age": 36,
        "planet": "Earth",  # select defaults to the first option
        "sub": True,
        "level": 0,  # slider defaults to min
    }
    by_type = {node["type"]: node for node in tree["children"]}
    assert by_type["text_input"]["props"]["placeholder"] == "type here"
    assert by_type["select"]["props"]["options"] == ["Earth", "Mars"]
    assert by_type["slider"]["props"]["min"] == 0
    assert by_type["slider"]["props"]["max"] == 10
    # Specs are recorded for server-side coercion.
    assert session.input_specs[by_type["select"]["id"]]["options"] == ["Earth", "Mars"]


def test_input_values_round_trip_through_dispatch() -> None:
    seen: dict[str, Any] = {}
    app = build_inputs_app(seen)
    session, tree = render(app)
    ids = {node["type"]: node["id"] for node in tree["children"]}

    def change(node_type: str, raw: str) -> None:
        dispatch_event(app, session, EventMessage(ids[node_type], "change", raw))

    change("number_input", "41")
    assert seen["age"] == 41 and isinstance(seen["age"], int)
    change("number_input", "4.5")
    assert seen["age"] == 4.5
    change("checkbox", "false")
    assert seen["sub"] is False
    change("select", "Mars")
    assert seen["planet"] == "Mars"
    change("slider", "7")
    assert seen["level"] == 7
    change("slider", "999")  # clamped into range
    assert seen["level"] == 10
    change("textarea", "a long bio")
    assert seen["bio"] == "a long bio"


def test_invalid_change_values_are_rejected() -> None:
    seen: dict[str, Any] = {}
    app = build_inputs_app(seen)
    session, tree = render(app)
    ids = {node["type"]: node["id"] for node in tree["children"]}

    with pytest.raises(DispatchError):
        dispatch_event(app, session, EventMessage(ids["number_input"], "change", "abc"))
    assert seen["age"] == 36  # stored value unchanged after rejection
    with pytest.raises(DispatchError):
        dispatch_event(app, session, EventMessage(ids["select"], "change", "Pluto"))
    with pytest.raises(DispatchError):
        dispatch_event(app, session, EventMessage(ids["checkbox"], "change", "yes"))


def test_text_input_placeholder_and_disabled_props() -> None:
    app = ui.App(title="TI")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.text_input("A", value="")
        page.text_input("B", value="", placeholder="hint", disabled=True)

    _session, tree = render(app)
    first, second = tree["children"]
    assert first["props"] == {"label": "A", "value": ""}
    assert second["props"] == {
        "label": "B",
        "value": "",
        "placeholder": "hint",
        "disabled": True,
    }


def test_select_validation() -> None:
    app = ui.App(title="S")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.select("Empty", [])

    with pytest.raises(ValueError):
        app.render(make_session())

    @app.page("/bad")
    def bad(page: ui.Page) -> None:
        page.select("Bad", ["a"], value="zzz")

    with pytest.raises(ValueError):
        app.render(make_session(path="/bad"))


# -- toast effects ---------------------------------------------------------------------


def test_toast_queues_effect_on_session() -> None:
    app = ui.App(title="T")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.button("Ping", on_click=lambda: page.toast("pong", variant="success"))

    session, tree = render(app)
    assert session.effects == []  # nothing queued by the render itself
    button_id = tree["children"][0]["id"]
    dispatch_event(app, session, EventMessage(button_id, "click"))
    assert session.effects == [{"type": "toast", "message": "pong", "variant": "success"}]
    # Draining delivers each effect exactly once.
    assert session.drain_effects() == [{"type": "toast", "message": "pong", "variant": "success"}]
    assert session.drain_effects() == []


def test_toast_variant_validation() -> None:
    app = ui.App(title="T")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.toast("boom", variant="loud")  # type: ignore[arg-type]

    with pytest.raises(ValueError):
        app.render(make_session())


# -- modal --------------------------------------------------------------------------------


def build_modal_app() -> ui.App:
    app = ui.App(title="M")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.button("Open", on_click=lambda: page.open_modal("demo"))
        with page.modal("demo", "Demo dialog"):
            page.text("inside")

    return app


def test_modal_hidden_until_opened_then_close_event() -> None:
    app = build_modal_app()
    session, tree = render(app)
    assert types(tree) == ["button"]  # closed: nothing rendered

    button_id = tree["children"][0]["id"]
    tree = dispatch_event(app, session, EventMessage(button_id, "click"))
    assert types(tree) == ["button", "modal", "text"]  # modal + its child
    modal = tree["children"][1]
    assert modal["props"]["title"] == "Demo dialog"
    assert [child["props"]["text"] for child in modal["children"]] == ["inside"]

    # The built-in close path: a "close" event on the modal element.
    tree = dispatch_event(app, session, EventMessage(modal["id"], "close"))
    assert types(tree) == ["button"]
    assert session.modals["demo"] is False


def test_close_modal_helper() -> None:
    app = ui.App(title="M2")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.button("Shut", on_click=lambda: page.close_modal("m"))
        with page.modal("m", "T"):
            page.text("x")

    session = make_session()
    session.modals["m"] = True  # as a previous open_modal() call left it
    _session, tree = render(app, session)
    assert "modal" in types(tree)
    button_id = tree["children"][0]["id"]
    tree = dispatch_event(app, session, EventMessage(button_id, "click"))
    assert "modal" not in types(tree)


# -- theming ---------------------------------------------------------------------------------


def test_app_theme_validation_and_tree() -> None:
    app = ui.App(title="Dark", theme="dark")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.text("x")

    _session, tree = render(app)
    assert tree["theme"] == "dark"
    with pytest.raises(ValueError):
        ui.App(title="Bad", theme="neon")
