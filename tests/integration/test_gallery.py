"""Integration tests against examples/gallery.py via TestClient + WS.

The gallery is the Phase 3 acceptance app: one page exercising every
component. These tests drive it over the real protocol — session
creation, change events for the typed inputs, the modal open/close flow,
and toast effects delivered exactly once.
"""

from pathlib import Path
from typing import Any

from starlette.testclient import TestClient

import zolvane as ui
from zolvane.cli import load_app
from zolvane.server import create_app

GALLERY = Path(__file__).resolve().parents[2] / "examples" / "gallery.py"

EXPECTED_TYPES = {
    "heading",
    "text",
    "divider",
    "row",
    "button",
    "grid",
    "card",
    "metric",
    "badge",
    "image",
    "text_input",
    "textarea",
    "number_input",
    "select",
    "checkbox",
    "slider",
    "progress",
    "spinner",
    "table",
    "alert",
    "empty_state",
}


def walk(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for node in nodes:
        found.append(node)
        found.extend(walk(node.get("children", [])))
    return found


def make_client() -> TestClient:
    app = load_app(GALLERY)
    assert isinstance(app, ui.App)
    return TestClient(create_app(app))


def create_session(client: TestClient) -> dict[str, Any]:
    response = client.post("/api/sessions", json={"path": "/"})
    assert response.status_code == 200
    payload: dict[str, Any] = response.json()
    return payload


def summary_text(tree: dict[str, Any]) -> str:
    for node in walk(tree["children"]):
        if node["type"] == "text" and "Subscribed:" in str(node["props"].get("text", "")):
            return str(node["props"]["text"])
    raise AssertionError("gallery summary text not found")


def test_gallery_renders_every_component_type() -> None:
    client = make_client()
    payload = create_session(client)
    found = {node["type"] for node in walk(payload["tree"]["children"])}
    assert found >= EXPECTED_TYPES
    # The modal starts closed, so it is the one type absent initially.
    assert "modal" not in found
    assert payload["effects"] == []


def test_gallery_select_and_checkbox_changes_update_state() -> None:
    client = make_client()
    payload = create_session(client)
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_json(
            {"type": "event", "element_id": "key-planet", "event": "change", "value": "Jupiter"}
        )
        reply = ws.receive_json()
        assert reply["type"] == "tree"
        assert "from Jupiter" in summary_text(reply["tree"])

        ws.send_json(
            {"type": "event", "element_id": "key-subscribe", "event": "change", "value": "false"}
        )
        reply = ws.receive_json()
        assert "Subscribed: False" in summary_text(reply["tree"])

        ws.send_json({"type": "event", "element_id": "key-age", "event": "change", "value": "41"})
        reply = ws.receive_json()
        assert "age 41" in summary_text(reply["tree"])


def test_gallery_toast_effect_delivered_exactly_once() -> None:
    client = make_client()
    payload = create_session(client)
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_json({"type": "event", "element_id": "key-toast-success", "event": "click"})
        reply = ws.receive_json()
        assert reply["effects"] == [
            {"type": "toast", "message": "Saved successfully.", "variant": "success"}
        ]
        # A subsequent, unrelated reply does not repeat the toast.
        ws.send_json(
            {"type": "event", "element_id": "key-subscribe", "event": "change", "value": "false"}
        )
        reply = ws.receive_json()
        assert reply["effects"] == []


def test_gallery_modal_open_and_close_flow() -> None:
    client = make_client()
    payload = create_session(client)
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_json({"type": "event", "element_id": "key-open-modal", "event": "click"})
        reply = ws.receive_json()
        modals = [n for n in walk(reply["tree"]["children"]) if n["type"] == "modal"]
        assert len(modals) == 1
        assert modals[0]["props"]["title"] == "A modal dialog"
        assert reply["effects"] == []

        # The built-in close event (× button / backdrop / Escape) closes it.
        ws.send_json({"type": "event", "element_id": modals[0]["id"], "event": "close"})
        reply = ws.receive_json()
        assert not [n for n in walk(reply["tree"]["children"]) if n["type"] == "modal"]

        # Reopen, then close via the in-dialog button wired to close_modal().
        ws.send_json({"type": "event", "element_id": "key-open-modal", "event": "click"})
        ws.receive_json()
        ws.send_json({"type": "event", "element_id": "key-close-modal", "event": "click"})
        reply = ws.receive_json()
        assert not [n for n in walk(reply["tree"]["children"]) if n["type"] == "modal"]
