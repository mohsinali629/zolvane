"""Unit tests for the Phase 4 additions: forms & validation, tabs,
dataframe, charts, stream_output, file_upload's return model, and the
async/generator handler dispatch rules.
"""

from collections.abc import AsyncIterator, Iterator
from typing import Any

import pytest

import zolvane as ui
from zolvane.server import DispatchError, EventMessage, dispatch_event, dispatch_event_async
from zolvane.session import Session, SessionStore, UploadedFile


def make_session(app: ui.App, path: str = "/") -> Session:
    store = SessionStore()
    session = store.create(path)
    app.render(session)
    return session


def find(tree: dict[str, Any], element_id: str) -> dict[str, Any]:
    stack = list(tree["children"])
    while stack:
        node = stack.pop()
        if node["id"] == element_id:
            return node
        stack.extend(node.get("children", []))
    raise AssertionError(f"node {element_id} not in tree")


def find_type(tree: dict[str, Any], node_type: str) -> dict[str, Any]:
    stack = list(tree["children"])
    while stack:
        node = stack.pop()
        if node["type"] == node_type:
            return node
        stack.extend(node.get("children", []))
    raise AssertionError(f"no {node_type} node in tree")


# -- forms -----------------------------------------------------------------


def make_form_app(calls: list[str]) -> ui.App:
    app = ui.App(title="Form")

    @app.page("/")
    def signup(page: ui.Page) -> None:
        def submit() -> None:
            calls.append("submit")
            page.state["done"] = True

        with page.form(on_submit=submit):
            page.text_input("Name", validate=ui.validators.required(), key="name")
            page.text_input("Email", validate=ui.validators.email(), key="email")
            page.submit_button("Sign up", key="go")
        if page.state.get("done"):
            page.text("Done")

    return app


def test_submit_with_invalid_values_shows_errors_and_skips_handler() -> None:
    calls: list[str] = []
    app = make_form_app(calls)
    session = make_session(app)
    tree = dispatch_event(
        app,
        session,
        EventMessage("key-go", "submit", values={"key-name": "  ", "key-email": "not-an-email"}),
    )
    assert calls == []  # on_submit NOT called
    assert find(tree, "key-name")["props"]["error"] == "This field is required"
    assert find(tree, "key-email")["props"]["error"] == "Enter a valid email address"
    assert all(
        node["type"] != "text" or node["props"].get("text") != "Done" for node in tree["children"]
    )


def test_submit_with_valid_values_calls_handler_and_clears_errors() -> None:
    calls: list[str] = []
    app = make_form_app(calls)
    session = make_session(app)
    dispatch_event(
        app, session, EventMessage("key-go", "submit", values={"key-name": "", "key-email": "x"})
    )
    assert session.form_errors  # errors recorded by the failed submit
    tree = dispatch_event(
        app,
        session,
        EventMessage(
            "key-go", "submit", values={"key-name": "Ada", "key-email": "ada@example.com"}
        ),
    )
    assert calls == ["submit"]
    assert session.form_errors == {}
    assert "error" not in find(tree, "key-name")["props"]
    assert any(node["props"].get("text") == "Done" for node in tree["children"])


def test_change_after_failed_submit_revalidates_that_field() -> None:
    calls: list[str] = []
    app = make_form_app(calls)
    session = make_session(app)
    dispatch_event(
        app, session, EventMessage("key-go", "submit", values={"key-name": "", "key-email": "x"})
    )
    # Fixing the name clears only the name error.
    tree = dispatch_event(app, session, EventMessage("key-name", "change", "Ada"))
    assert "error" not in find(tree, "key-name")["props"]
    assert find(tree, "key-email")["props"]["error"] == "Enter a valid email address"
    # Breaking it again brings the error back.
    tree = dispatch_event(app, session, EventMessage("key-name", "change", ""))
    assert find(tree, "key-name")["props"]["error"] == "This field is required"


def test_submit_to_non_submit_element_is_a_dispatch_error() -> None:
    calls: list[str] = []
    app = make_form_app(calls)
    session = make_session(app)
    with pytest.raises(DispatchError, match="not a form submit button"):
        dispatch_event(app, session, EventMessage("key-name", "submit", values={}))


def test_submit_button_outside_form_raises() -> None:
    app = ui.App(title="Bad")

    @app.page("/")
    def bad(page: ui.Page) -> None:
        page.submit_button("Nope")

    with pytest.raises(ValueError, match="inside a page.form"):
        make_session(app)


def test_coercion_failure_on_submit_becomes_a_field_error() -> None:
    app = ui.App(title="Age form")

    @app.page("/")
    def age_form(page: ui.Page) -> None:
        with page.form(on_submit=lambda: page.state.__setitem__("done", True)):
            page.number_input("Age", value=18, key="age")
            page.submit_button("Go", key="go")

    session = make_session(app)
    tree = dispatch_event(app, session, EventMessage("key-go", "submit", values={"key-age": "abc"}))
    assert "expects a numeric value" in find(tree, "key-age")["props"]["error"]
    assert not session.state.get("done")


# -- tabs --------------------------------------------------------------------


def make_tabs_app() -> ui.App:
    app = ui.App(title="Tabs")

    @app.page("/")
    def tabs_page(page: ui.Page) -> None:
        with page.tab_group():
            with page.tab("First"):
                page.text_input("In first", key="first-input")
            with page.tab("Second"):
                page.text("Second body")

    return app


def tab_nodes(tree: dict[str, Any]) -> list[dict[str, Any]]:
    group = find_type(tree, "tab_group")
    return list(group["children"])


def test_tabs_show_only_the_active_tab() -> None:
    app = make_tabs_app()
    session = make_session(app)
    tabs = tab_nodes(session.tree)  # type: ignore[arg-type]
    assert [tab["props"]["label"] for tab in tabs] == ["First", "Second"]
    assert tabs[0]["props"]["active"] is True
    assert [child["type"] for child in tabs[0]["children"]] == ["text_input"]
    assert tabs[1]["children"] == []  # inactive: sink-built, nothing rendered

    tree = dispatch_event(app, session, EventMessage(tabs[1]["id"], "click"))
    tabs = tab_nodes(tree)
    assert tabs[1]["props"]["active"] is True
    assert [child["type"] for child in tabs[1]["children"]] == ["text"]
    assert tabs[0]["children"] == []


def test_tab_switching_preserves_input_values_and_ids() -> None:
    app = make_tabs_app()
    session = make_session(app)
    dispatch_event(app, session, EventMessage("key-first-input", "change", "Ada"))
    tabs = tab_nodes(session.tree)  # type: ignore[arg-type]
    dispatch_event(app, session, EventMessage(tabs[1]["id"], "click"))
    tabs = tab_nodes(session.tree)  # type: ignore[arg-type]
    tree = dispatch_event(app, session, EventMessage(tabs[0]["id"], "click"))
    input_node = find(tree, "key-first-input")
    assert input_node["props"]["value"] == "Ada"


def test_tab_group_label_is_optional_and_additive() -> None:
    # M1a: label= names the tablist for assistive technology. The
    # pre-M1a call shape (no label) must keep working and must not
    # invent a label prop (the frontend defaults the name to "Tabs").
    app = ui.App(title="Tabs")

    @app.page("/")
    def tabs_page(page: ui.Page) -> None:
        with page.tab_group(label="Sections", key="named"):  # noqa: SIM117
            with page.tab("First"):
                page.text("First body")
        with page.tab_group(key="unnamed"):  # noqa: SIM117
            with page.tab("Only"):
                page.text("Only body")

    session = make_session(app)
    named = find(session.tree, "key-named")  # type: ignore[arg-type]
    unnamed = find(session.tree, "key-unnamed")  # type: ignore[arg-type]
    assert named["props"]["label"] == "Sections"
    assert "label" not in unnamed["props"]


def test_tab_outside_tab_group_raises() -> None:
    app = ui.App(title="Bad")

    @app.page("/")
    def bad(page: ui.Page) -> None:
        with page.tab("Alone"):
            page.text("x")

    with pytest.raises(ValueError, match="tab_group"):
        make_session(app)


# -- dataframe -----------------------------------------------------------------

ROWS = [
    {"name": "Bob", "age": 30},
    {"name": "Ada", "age": 25},
    {"name": "Cid", "age": 40},
]


def make_dataframe_app(**kwargs: Any) -> ui.App:
    app = ui.App(title="Data")

    @app.page("/")
    def data(page: ui.Page) -> None:
        page.dataframe(ROWS, page_size=2, **kwargs)

    return app


def frame(tree: dict[str, Any]) -> dict[str, Any]:
    return find_type(tree, "dataframe")


def names(node: dict[str, Any]) -> list[Any]:
    return [row[0] for row in node["props"]["rows"]]


def test_dataframe_paginates() -> None:
    app = make_dataframe_app()
    session = make_session(app)
    node = frame(session.tree)  # type: ignore[arg-type]
    assert node["props"]["page"] == 1
    assert node["props"]["pages"] == 2
    assert names(node) == ["Bob", "Ada"]
    next_button = node["children"][-1]
    tree = dispatch_event(app, session, EventMessage(next_button["id"], "click"))
    node = frame(tree)
    assert node["props"]["page"] == 2
    assert names(node) == ["Cid"]


def test_dataframe_sorting_toggles() -> None:
    app = make_dataframe_app()
    session = make_session(app)
    node = frame(session.tree)  # type: ignore[arg-type]
    age_header = node["children"][1]  # columns: name, age
    tree = dispatch_event(app, session, EventMessage(age_header["id"], "click"))
    node = frame(tree)
    assert node["props"]["sort_index"] == 1
    assert node["props"]["sort_dir"] == "asc"
    assert names(node) == ["Ada", "Bob"]  # ages 25, 30 on page 1
    tree = dispatch_event(app, session, EventMessage(age_header["id"], "click"))
    node = frame(tree)
    assert node["props"]["sort_dir"] == "desc"
    assert names(node) == ["Cid", "Bob"]  # ages 40, 30 on page 1


def test_dataframe_state_does_not_leak_between_dataframes_or_sessions() -> None:
    app = ui.App(title="Two frames")

    @app.page("/")
    def data(page: ui.Page) -> None:
        page.dataframe(ROWS, page_size=2, key="one")
        page.dataframe(ROWS, page_size=2, key="two")

    store = SessionStore()
    session_a = store.create("/")
    app.render(session_a)
    session_b = store.create("/")
    app.render(session_b)

    frames_a = [n for n in session_a.tree["children"] if n["type"] == "dataframe"]  # type: ignore[index]
    age_header = frames_a[0]["children"][1]
    dispatch_event(app, session_a, EventMessage(age_header["id"], "click"))

    frames_a = [n for n in session_a.tree["children"] if n["type"] == "dataframe"]  # type: ignore[index]
    assert frames_a[0]["props"]["sort_index"] == 1
    assert frames_a[1]["props"]["sort_index"] is None  # second dataframe untouched
    frames_b = [n for n in session_b.tree["children"] if n["type"] == "dataframe"]  # type: ignore[index]
    assert frames_b[0]["props"]["sort_index"] is None  # other session untouched


# -- charts ----------------------------------------------------------------------


def test_chart_node_props() -> None:
    app = ui.App(title="Charts")

    @app.page("/")
    def charts(page: ui.Page) -> None:
        page.chart("bar", [{"label": "A", "value": 3}, {"label": "B", "value": 5}], title="Sales")

    session = make_session(app)
    node = find_type(session.tree, "chart")  # type: ignore[arg-type]
    assert node["props"]["kind"] == "bar"
    assert node["props"]["title"] == "Sales"
    assert node["props"]["data"] == [{"label": "A", "value": 3}, {"label": "B", "value": 5}]


@pytest.mark.parametrize(
    "data",
    [
        [],
        [{"label": "A", "value": float("nan")}],
        [{"label": "A", "value": float("inf")}],
        [{"label": "A", "value": True}],
        [{"label": "A", "value": "3"}],
        [{"label": "A"}],
        ["not-a-dict"],
    ],
)
def test_chart_rejects_bad_data(data: Any) -> None:
    app = ui.App(title="Charts")

    @app.page("/")
    def charts(page: ui.Page) -> None:
        page.chart("line", data)

    with pytest.raises(ValueError):
        make_session(app)


def test_chart_rejects_bad_kind() -> None:
    app = ui.App(title="Charts")

    @app.page("/")
    def charts(page: ui.Page) -> None:
        page.chart("pie", [{"label": "A", "value": 1}])

    with pytest.raises(ValueError, match="kind"):
        make_session(app)


# -- streaming / handler kinds -----------------------------------------------------


def test_stream_output_uses_session_buffer() -> None:
    app = ui.App(title="Stream")

    @app.page("/")
    def main(page: ui.Page) -> None:
        page.stream_output("answer", text="initial")

    session = make_session(app)
    node = find_type(session.tree, "stream_output")  # type: ignore[arg-type]
    assert node["props"] == {"stream_key": "answer", "text": "initial", "stream_seq": 0}
    session.streams["answer"] = "initial plus more"
    tree = app.render(session)
    node = find_type(tree, "stream_output")
    assert node["props"]["text"] == "initial plus more"


def test_generator_button_without_stream_into_raises() -> None:
    def gen() -> Iterator[str]:
        yield "x"

    app = ui.App(title="Bad")

    @app.page("/")
    def bad(page: ui.Page) -> None:
        page.button("Go", on_click=gen)

    with pytest.raises(ValueError, match="stream_into"):
        make_session(app)


def test_generator_button_in_sync_dispatch_is_a_clear_error() -> None:
    def gen() -> Iterator[str]:
        yield "x"

    app = ui.App(title="Gen")

    @app.page("/")
    def main(page: ui.Page) -> None:
        page.stream_output("s")
        page.button("Go", on_click=gen, stream_into="s", key="go")

    session = make_session(app)
    assert session.stream_targets == {"key-go": "s"}
    with pytest.raises(DispatchError, match="stream"):
        dispatch_event(app, session, EventMessage("key-go", "click"))


async def test_async_handler_is_awaited() -> None:
    app = ui.App(title="Async")

    @app.page("/")
    def main(page: ui.Page) -> None:
        page.text(f"Count: {page.state.get('count', 0)}")

        async def increment() -> None:
            page.state["count"] = page.state.get("count", 0) + 1

        page.button("Increment", on_click=increment, key="inc")

    session = make_session(app)
    tree = await dispatch_event_async(app, session, EventMessage("key-inc", "click"))
    assert find_type(tree, "text")["props"]["text"] == "Count: 1"


async def test_async_generator_handler_is_a_clear_dispatch_error() -> None:
    async def agen() -> AsyncIterator[str]:
        yield "x"

    app = ui.App(title="Bad")

    @app.page("/")
    def main(page: ui.Page) -> None:
        page.stream_output("s")
        page.button("Go", on_click=agen, stream_into="s", key="go")  # type: ignore[arg-type]

    session = make_session(app)
    with pytest.raises(DispatchError, match="async generator"):
        await dispatch_event_async(app, session, EventMessage("key-go", "click"))


# -- file upload return model --------------------------------------------------------


def test_file_upload_returns_none_then_the_uploaded_file() -> None:
    captured: list[Any] = []
    app = ui.App(title="Upload")

    @app.page("/")
    def main(page: ui.Page) -> None:
        captured.append(page.file_upload("Pick a file", key="file"))

    session = make_session(app)
    assert captured[-1] is None
    session.uploads["key-file"] = UploadedFile(
        name="hello.txt", size=5, content_type="text/plain", data=b"hello"
    )
    session.inputs["key-file"] = {"name": "hello.txt", "size": 5, "content_type": "text/plain"}
    app.render(session)
    uploaded = captured[-1]
    assert uploaded is not None
    assert uploaded.name == "hello.txt"
    assert uploaded.size == 5
    assert uploaded.content_type == "text/plain"
    assert uploaded.read() == b"hello"
    assert uploaded.text() == "hello"
    node = find(session.tree, "key-file")  # type: ignore[arg-type]
    assert node["props"]["value"] == {"name": "hello.txt", "size": 5, "content_type": "text/plain"}
