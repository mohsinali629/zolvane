"""M1b: app-logger error lines carry a correlation tag, not the id."""

import logging
from typing import Any

import pytest
from starlette.testclient import TestClient

import zolvane as ui
from zolvane._log_redaction import session_correlation_id
from zolvane.server import create_app


def make_failing_app() -> ui.App:
    app = ui.App(title="Failing")

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.heading("Home")

        def boom() -> None:
            raise RuntimeError("synthetic handler failure")

        page.button("Boom", on_click=boom)

    return app


def test_handler_exception_log_has_tag_not_session_id(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = TestClient(create_app(make_failing_app()))
    payload: dict[str, Any] = client.post("/api/sessions", json={"path": "/"}).json()
    session_id = payload["session_id"]
    button_id = next(node["id"] for node in payload["tree"]["children"] if node["type"] == "button")
    with (
        caplog.at_level(logging.ERROR, logger="zolvane.server"),
        client.websocket_connect(f"/ws/{session_id}") as ws,
    ):
        ws.send_json({"type": "event", "element_id": button_id, "event": "click"})
        ws.receive_json()
    assert session_id not in caplog.text
    assert session_correlation_id(session_id) in caplog.text
