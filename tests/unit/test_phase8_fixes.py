"""Regression tests for the Phase 8 confirmed-fix batch (the expert
panel's five confirmed bugs, each independently reproduced before the
fix — see ``ZOLVANE_PANEL_REVIEW_ANALYSIS.md``):

1. Dispatch rejects element ids that are registered but not present
   in the session's rendered tree (closed-modal / inactive-tab
   handlers were invocable by a client that guessed the id). The same
   rule covers form submits: a submit payload cannot write or
   validate a sink-built form field (section 1b below).
2. ``cli._port_in_use`` picks the socket family from the host (IPv6
   hosts always reported "in use" on a free port).
3. ``_normalize_table`` takes the header as the union of dict-row
   keys (keys first appearing in a later row were silently dropped).
4. ``Page.dataframe`` keeps ``None`` rows last in both sort
   directions (descending used to flip them to the front).

Fix 5 (dependency/config hygiene and the ``Cache-Control: no-store``
header) is covered in ``tests/integration/test_phase6_security.py``
and by the packaging/build checks.
"""

import socket
from typing import Any

import pytest

import zolvane as ui
from zolvane.cli import _port_in_use
from zolvane.server import DispatchError, EventMessage, dispatch_event
from zolvane.session import Session


def make_session() -> Session:
    return Session(session_id="test-session", path="/")


def walk(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for node in nodes:
        found.append(node)
        found.extend(walk(node.get("children", [])))
    return found


def tree_ids(tree: dict[str, Any]) -> set[str]:
    return {str(node["id"]) for node in walk(tree["children"])}


# -- 1. dispatch is limited to the rendered tree --------------------------------


def build_modal_app(calls: list[str]) -> ui.App:
    app = ui.App(title="Modal dispatch")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.button("Open", on_click=lambda: page.open_modal("m"))
        with page.modal("m", "Dialog"):
            page.button("Hidden action", on_click=lambda: calls.append("clicked"))
            page.text_input("Secret", on_change=lambda: calls.append("changed"))

    return app


def registry_ids(session: Session, kind: str) -> list[str]:
    return [eid for eid, element_kind in session.elements.items() if element_kind == kind]


def test_closed_modal_button_cannot_be_dispatched() -> None:
    calls: list[str] = []
    app = build_modal_app(calls)
    session = make_session()
    tree = app.render(session)
    (hidden_id,) = [eid for eid in registry_ids(session, "button") if eid not in tree_ids(tree)]
    with pytest.raises(DispatchError, match="not in the current tree"):
        dispatch_event(app, session, EventMessage(hidden_id, "click"))
    assert calls == []  # the hidden handler never ran


def test_closed_modal_input_change_cannot_be_dispatched() -> None:
    calls: list[str] = []
    app = build_modal_app(calls)
    session = make_session()
    tree = app.render(session)
    (hidden_id,) = [eid for eid in registry_ids(session, "text_input") if eid not in tree_ids(tree)]
    with pytest.raises(DispatchError, match="not in the current tree"):
        dispatch_event(app, session, EventMessage(hidden_id, "change", "crafted"))
    assert calls == []  # on_change never ran
    assert hidden_id not in session.inputs  # and no value was stored


def test_open_modal_button_dispatches_normally() -> None:
    calls: list[str] = []
    app = build_modal_app(calls)
    session = make_session()
    tree = app.render(session)
    open_id = next(node["id"] for node in tree["children"] if node["type"] == "button")
    tree = dispatch_event(app, session, EventMessage(open_id, "click"))
    (hidden_id,) = [eid for eid in registry_ids(session, "button") if eid != open_id]
    assert hidden_id in tree_ids(tree)  # now rendered, so dispatchable
    dispatch_event(app, session, EventMessage(hidden_id, "click"))
    assert calls == ["clicked"]


def build_tabs_app(calls: list[str]) -> ui.App:
    app = ui.App(title="Tab dispatch")

    @app.page("/")
    def home(page: ui.Page) -> None:
        with page.tab_group():
            with page.tab("First"):
                page.button("First action", on_click=lambda: calls.append("first"))
            with page.tab("Second"):
                page.button("Second action", on_click=lambda: calls.append("second"))

    return app


def test_inactive_tab_button_cannot_be_dispatched_until_active() -> None:
    calls: list[str] = []
    app = build_tabs_app(calls)
    session = make_session()
    tree = app.render(session)
    first_id, second_id = registry_ids(session, "button")
    assert first_id in tree_ids(tree)
    assert second_id not in tree_ids(tree)  # inactive tab: sink-built

    # The active tab's button dispatches normally.
    dispatch_event(app, session, EventMessage(first_id, "click"))
    assert calls == ["first"]

    # The inactive tab's button is rejected and its handler never runs.
    with pytest.raises(DispatchError, match="not in the current tree"):
        dispatch_event(app, session, EventMessage(second_id, "click"))
    assert calls == ["first"]

    # Switch to the second tab (its header button is in the tree), and
    # the same id becomes dispatchable.
    group = next(node for node in tree["children"] if node["type"] == "tab_group")
    second_tab_id = group["children"][1]["id"]
    tree = dispatch_event(app, session, EventMessage(second_tab_id, "click"))
    assert second_id in tree_ids(tree)
    dispatch_event(app, session, EventMessage(second_id, "click"))
    assert calls == ["first", "second"]


# -- 2. _port_in_use address family ----------------------------------------------


def free_port(family: int, host: str) -> int:
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def test_port_in_use_free_ipv4_port() -> None:
    assert _port_in_use("127.0.0.1", free_port(socket.AF_INET, "127.0.0.1")) is False


@pytest.mark.skipif(not socket.has_ipv6, reason="IPv6 not available on this host")
def test_port_in_use_free_ipv6_port() -> None:
    # Regression: the AF_INET-only socket made every IPv6 host report
    # "in use" even on a completely free port.
    assert _port_in_use("::", free_port(socket.AF_INET6, "::")) is False
    assert _port_in_use("::1", free_port(socket.AF_INET6, "::1")) is False


def test_port_in_use_bound_port() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as held:
        held.bind(("127.0.0.1", 0))
        port = int(held.getsockname()[1])
        assert _port_in_use("127.0.0.1", port) is True


# -- 3. table header is the union of keys -----------------------------------------


def table_node(rows: Any, columns: Any = None) -> dict[str, Any]:
    app = ui.App(title="Tables")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.table(rows, columns)

    tree = app.render(make_session())
    return tree["children"][0]


def test_table_header_unions_keys_from_later_rows() -> None:
    node = table_node([{"a": 1}, {"a": 2, "b": 99}])
    assert node["props"]["columns"] == ["a", "b"]
    # The missing cell is None — the same empty cell _cell() has always
    # produced for a missing value.
    assert node["props"]["rows"] == [[1, None], [2, 99]]


def test_table_header_union_keeps_first_seen_order() -> None:
    node = table_node([{"b": 1}, {"a": 2, "b": 3}, {"c": 4}])
    assert node["props"]["columns"] == ["b", "a", "c"]
    assert node["props"]["rows"] == [[1, None, None], [3, 2, None], [None, None, 4]]


def test_table_explicit_columns_still_win() -> None:
    node = table_node([{"a": 1}, {"a": 2, "b": 99}], columns=["a"])
    assert node["props"]["columns"] == ["a"]
    assert node["props"]["rows"] == [[1], [2]]


# -- 4. dataframe None rows stay last in both directions ---------------------------


def sort_values(rows: list[dict[str, Any]]) -> tuple[list[Any], list[Any]]:
    """Render a one-column dataframe; return (ascending, descending)
    value orders from clicking its header button twice."""
    app = ui.App(title="Data")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.dataframe(rows, page_size=50)

    session = make_session()
    tree = app.render(session)
    frame = tree["children"][0]
    header_button_id = frame["children"][0]["id"]
    dispatch_event(app, session, EventMessage(header_button_id, "click"))
    ascending = [row[0] for row in session.tree["children"][0]["props"]["rows"]]  # type: ignore[index]
    dispatch_event(app, session, EventMessage(header_button_id, "click"))
    descending = [row[0] for row in session.tree["children"][0]["props"]["rows"]]  # type: ignore[index]
    return ascending, descending


def test_dataframe_none_rows_last_in_both_directions() -> None:
    ascending, descending = sort_values([{"v": 2}, {"v": None}, {"v": 1}, {"v": None}])
    assert ascending == [1, 2, None, None]
    assert descending == [2, 1, None, None]


def test_dataframe_none_rows_last_with_string_values() -> None:
    ascending, descending = sort_values([{"v": "b"}, {"v": None}, {"v": "a"}])
    assert ascending == ["a", "b", None]
    assert descending == ["b", "a", None]


# -- 1b. submit payloads cannot reach sink-built form fields --------------------
#
# The dispatch tree check (fix 1) guards the dispatched element, but a
# form submit carries a `values` payload for every field of the form —
# and fields built into a sink (closed modal, inactive tab) are
# registered as form fields. Before this fix, a crafted submit could
# write such a field's value (and run its validator) even though the
# client never saw the field.


def build_hidden_field_form(
    seen: dict[str, Any], submitted: list[dict[str, Any]], *, validate_secret: bool = False
) -> ui.App:
    app = ui.App(title="Hidden field form")

    @app.page("/")
    def home(page: ui.Page) -> None:
        def on_submit() -> None:
            submitted.append(dict(seen))

        with page.form(on_submit=on_submit):
            seen["vis"] = page.text_input("Visible", key="vis")
            with page.modal("hidden", "Hidden"):
                if validate_secret:
                    seen["secret"] = page.text_input(
                        "Secret", key="secret", validate=ui.validators.required()
                    )
                else:
                    seen["secret"] = page.text_input("Secret", key="secret")
            page.submit_button("Send", key="send")

    return app


def test_submit_ignores_values_for_fields_in_a_closed_modal() -> None:
    seen: dict[str, Any] = {}
    submitted: list[dict[str, Any]] = []
    app = build_hidden_field_form(seen, submitted)
    session = make_session()
    app.render(session)
    dispatch_event(
        app,
        session,
        EventMessage(
            "key-send",
            "submit",
            values={"key-vis": "hello", "key-secret": "crafted"},
        ),
    )
    assert session.inputs.get("key-vis") == "hello"
    assert "key-secret" not in session.inputs
    assert len(submitted) == 1
    assert submitted[0]["vis"] == "hello"
    assert submitted[0]["secret"] == ""  # the default, not the crafted value


def test_submit_not_blocked_by_validator_of_field_in_a_closed_modal() -> None:
    seen: dict[str, Any] = {}
    submitted: list[dict[str, Any]] = []
    app = build_hidden_field_form(seen, submitted, validate_secret=True)
    session = make_session()
    app.render(session)
    dispatch_event(
        app,
        session,
        EventMessage("key-send", "submit", values={"key-vis": "hello"}),
    )
    assert len(submitted) == 1
    assert "key-secret" not in session.form_errors


def test_submit_stores_field_once_its_modal_is_open() -> None:
    seen: dict[str, Any] = {}
    submitted: list[dict[str, Any]] = []
    app = build_hidden_field_form(seen, submitted)
    session = make_session()
    app.render(session)
    # The filter is visibility, not a ban on the field: with the modal
    # open (the state page.open_modal sets), the same submit stores it.
    session.modals["hidden"] = True
    app.render(session)
    dispatch_event(
        app,
        session,
        EventMessage(
            "key-send",
            "submit",
            values={"key-vis": "hello", "key-secret": "now-visible"},
        ),
    )
    assert session.inputs.get("key-secret") == "now-visible"
    assert len(submitted) == 1
    assert submitted[0]["secret"] == "now-visible"
