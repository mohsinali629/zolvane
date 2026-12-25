"""Unit tests: M1c reference experience additions.

Covers the additive Page API (``alert``, ``empty_state``,
``announce``, ``button(selected=...)``, ``form(error_summary=...,
dirty_indicator=...)``) at the tree/effects level. Rendering,
roles and the dirty indicator's browser behaviour are covered by
``frontend/src/m1c.test.tsx``; the Inbox workflow end-to-end by
``tests/integration/test_project_inbox.py``.
"""

from typing import Any

import pytest

import zolvane as ui
from zolvane.app import MAX_QUEUED_ANNOUNCEMENTS
from zolvane.server import EventMessage, dispatch_event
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


def nodes_of(tree: dict[str, Any], node_type: str) -> list[dict[str, Any]]:
    return [node for node in walk(tree["children"]) if node["type"] == node_type]


# -- alert --------------------------------------------------------------------


def test_alert_defaults_and_variants() -> None:
    app = ui.App(title="Alerts")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.alert("Plain note.")
        page.alert("Saved.", variant="success", title="Done")
        page.alert("Careful.", variant="warning")
        page.alert("Broken.", variant="error")

    _session, tree = render(app)
    alerts = nodes_of(tree, "alert")
    assert [a["props"] for a in alerts] == [
        {"message": "Plain note."},
        {"message": "Saved.", "variant": "success", "title": "Done"},
        {"message": "Careful.", "variant": "warning"},
        {"message": "Broken.", "variant": "error"},
    ]


def test_alert_rejects_unknown_variant() -> None:
    app = ui.App(title="Alerts")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.alert("Nope.", variant="danger")  # toast/badge vocabulary, not alert

    with pytest.raises(ValueError, match="alert variant"):
        render(app)


# -- empty_state ---------------------------------------------------------------


def test_empty_state_title_and_description() -> None:
    app = ui.App(title="Empty")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.empty_state("No results.")
        page.empty_state("Nothing here.", description="Create the first record.")

    _session, tree = render(app)
    states = nodes_of(tree, "empty_state")
    assert [s["props"] for s in states] == [
        {"title": "No results."},
        {"title": "Nothing here.", "description": "Create the first record."},
    ]


# -- announce -------------------------------------------------------------------


def test_announce_queues_effect_once() -> None:
    app = ui.App(title="Announce")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.button(
            "Go",
            key="go",
            on_click=lambda: page.announce("3 projects found"),
        )
        page.button(
            "Fail",
            key="fail",
            on_click=lambda: page.announce("Save failed", politeness="assertive"),
        )

    session, _tree = render(app)
    dispatch_event(app, session, EventMessage(element_id="key-go", event="click"))
    assert session.drain_effects() == [
        {"type": "announce", "message": "3 projects found", "politeness": "polite"}
    ]
    dispatch_event(app, session, EventMessage(element_id="key-fail", event="click"))
    assert session.drain_effects() == [
        {"type": "announce", "message": "Save failed", "politeness": "assertive"}
    ]
    # Delivered exactly once: a later render queues nothing new.
    render(app, session)
    assert session.drain_effects() == []


def test_announce_rejects_unknown_politeness() -> None:
    app = ui.App(title="Announce")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.announce("Hi", politeness="loud")

    with pytest.raises(ValueError, match="announce politeness"):
        render(app)


def test_announce_queue_is_capped() -> None:
    app = ui.App(title="Announce")

    @app.page("/")
    def home(page: ui.Page) -> None:
        for index in range(MAX_QUEUED_ANNOUNCEMENTS + 5):
            page.announce(f"message {index}")

    session, _tree = render(app)
    effects = session.drain_effects()
    assert len(effects) == MAX_QUEUED_ANNOUNCEMENTS
    assert effects[0]["message"] == "message 0"


# -- button selected -------------------------------------------------------------


def test_button_selected_prop_only_when_true() -> None:
    app = ui.App(title="Select")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.button("Current", key="a", variant="secondary", selected=True, on_click=lambda: None)
        page.button("Other", key="b", variant="secondary", on_click=lambda: None)
        page.button(
            "Disabled current",
            key="c",
            variant="secondary",
            selected=True,
            disabled=True,
            on_click=lambda: None,
        )

    _session, tree = render(app)
    buttons = {b["id"]: b for b in nodes_of(tree, "button")}
    assert buttons["key-a"]["props"]["selected"] is True
    assert "selected" not in buttons["key-b"]["props"]
    assert buttons["key-c"]["props"]["selected"] is True


# -- form error summary + dirty indicator -----------------------------------------


def _form_app(**form_kwargs: Any) -> ui.App:
    app = ui.App(title="Form")

    @app.page("/")
    def home(page: ui.Page) -> None:
        with page.form(on_submit=lambda: None, key="edit", **form_kwargs):
            page.text_input(
                "Project name",
                validate=ui.validators.required(),
                key="name",
            )
            page.text_input("Team", validate=ui.validators.required(), key="team")
            page.submit_button("Save", key="save")

    return app


def test_error_summary_absent_without_errors_or_opt_in() -> None:
    _session, tree = render(_form_app(error_summary=True))
    assert nodes_of(tree, "form_error_summary") == []

    session = make_session()
    session.form_errors["key-name"] = "This field is required"
    _session, tree = render(_form_app(), session)
    assert nodes_of(tree, "form_error_summary") == []


def test_error_summary_lists_failing_fields_first() -> None:
    session = make_session()
    session.form_errors["key-team"] = "This field is required"
    session.form_errors["key-name"] = "This field is required"
    _session, tree = render(_form_app(error_summary=True), session)

    form = nodes_of(tree, "form")[0]
    summary = form["children"][0]
    assert summary["type"] == "form_error_summary"
    assert summary["id"] == "key-edit-error-summary"
    # Field order is builder order, not error-dict order.
    assert summary["props"]["errors"] == [
        {"field_id": "key-name", "label": "Project name", "message": "This field is required"},
        {"field_id": "key-team", "label": "Team", "message": "This field is required"},
    ]


def test_error_summary_does_not_shift_positional_ids() -> None:
    def build(with_summary: bool) -> dict[str, Any]:
        app = ui.App(title="Ids")

        @app.page("/")
        def home(page: ui.Page) -> None:
            with page.form(on_submit=lambda: None, key="edit", error_summary=with_summary):
                page.text_input("Name", validate=ui.validators.required(), key="name")
                page.submit_button("Save")
            page.button("After", on_click=lambda: None)

        session = make_session()
        session.form_errors["key-name"] = "This field is required"
        return app.render(session)

    plain = build(False)
    summarised = build(True)
    after_plain = nodes_of(plain, "button")[0]
    after_summarised = nodes_of(summarised, "button")[0]
    assert after_plain["id"] == after_summarised["id"]


def test_dirty_indicator_prop_only_when_opted_in() -> None:
    _session, tree = render(_form_app(dirty_indicator=True))
    assert nodes_of(tree, "form")[0]["props"] == {"dirty_indicator": True}

    _session, tree = render(_form_app())
    assert nodes_of(tree, "form")[0]["props"] == {}
