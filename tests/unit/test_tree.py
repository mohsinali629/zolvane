"""Unit tests: page building, UI tree shape, serialisation, stable ids."""

import json

import pytest

import zolvane as ui
from zolvane.session import Session


def make_session(path: str = "/") -> Session:
    return Session(session_id="test-session", path=path)


def build_counter_app() -> ui.App:
    app = ui.App(title="Counter")

    @app.page("/")
    def counter(page: ui.Page) -> None:
        count = page.state.get("count", 0)
        page.heading("Counter")
        page.text(f"Count: {count}")

        def increment() -> None:
            page.state["count"] = count + 1

        page.button("Increment", on_click=increment)

    return app


def test_tree_shape_and_props() -> None:
    app = build_counter_app()
    tree = app.render(make_session())
    assert tree["type"] == "page"
    children = tree["children"]
    assert [node["type"] for node in children] == ["heading", "text", "button"]
    assert children[0]["props"] == {"text": "Counter"}
    assert children[1]["props"] == {"text": "Count: 0"}
    assert children[2]["props"] == {"label": "Increment"}
    for node in children:
        assert set(node) == {"type", "id", "props"}


def test_tree_is_json_serialisable_and_handlers_are_not_serialised() -> None:
    app = build_counter_app()
    session = make_session()
    tree = app.render(session)
    encoded = json.dumps(tree)  # would raise if a callable leaked into the tree
    assert "increment" not in encoded
    # ...but the handler is registered server-side for the button element.
    button_id = tree["children"][2]["id"]
    assert callable(session.handlers[button_id]["click"])


def test_element_ids_are_stable_across_rerenders() -> None:
    app = build_counter_app()
    session = make_session()
    first = [node["id"] for node in app.render(session)["children"]]
    second = [node["id"] for node in app.render(session)["children"]]
    assert first == second == ["el-0", "el-1", "el-2"]


def test_text_input_returns_default_then_stored_value() -> None:
    seen: list[str] = []
    app = ui.App(title="Form")

    @app.page("/")
    def form(page: ui.Page) -> None:
        seen.append(page.text_input("Name", value="anon"))

    session = make_session()
    app.render(session)
    assert seen[-1] == "anon"
    input_id = session.tree["children"][0]["id"]  # type: ignore[index]
    session.inputs[input_id] = "Ada"
    tree = app.render(session)
    assert seen[-1] == "Ada"
    assert tree["children"][0]["props"]["value"] == "Ada"


def test_render_unknown_path_raises() -> None:
    app = build_counter_app()
    with pytest.raises(LookupError):
        app.render(make_session(path="/nope"))


def test_button_requires_callable() -> None:
    app = ui.App(title="Bad")

    @app.page("/")
    def bad(page: ui.Page) -> None:
        page.button("Broken", on_click="not-a-callable")  # type: ignore[arg-type]

    with pytest.raises(TypeError):
        app.render(make_session())


def test_page_path_must_start_with_slash() -> None:
    app = ui.App(title="Bad")
    with pytest.raises(ValueError):
        app.page("relative")


def test_duplicate_page_registration_raises() -> None:
    app = ui.App(title="Dup")

    @app.page("/")
    def first(page: ui.Page) -> None:
        page.text("first")

    with pytest.raises(ValueError, match="already registered"):

        @app.page("/")
        def second(page: ui.Page) -> None:
            page.text("second")

    # The original registration is untouched by the rejected duplicate.
    tree = app.render(make_session())
    assert tree["children"][0]["props"] == {"text": "first"}
