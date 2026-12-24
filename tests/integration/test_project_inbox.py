"""Project Inbox example behaviour (M0-lite baseline fixture).

Drives examples/project_inbox.py over TestClient + WebSocket exactly
as a browser would: search commit, select, invalid submit, valid
save, delayed save (env-var fixture), and session isolation.
"""

import time
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from zolvane.cli import load_app
from zolvane.server import create_app

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "project_inbox.py"


def make_client() -> TestClient:
    return TestClient(create_app(load_app(EXAMPLE)))


def walk(node: dict[str, Any]) -> list[dict[str, Any]]:
    nodes = [node]
    for child in node.get("children", []):
        nodes.extend(walk(child))
    return nodes


def texts(tree: dict[str, Any]) -> list[str]:
    return [
        str(node["props"]["text"])
        for node in walk(tree)
        if node["type"] == "text" and "text" in node["props"]
    ]


def find(tree: dict[str, Any], element_id: str) -> dict[str, Any]:
    for node in walk(tree):
        if node.get("id") == element_id:
            return node
    raise AssertionError(f"node {element_id} not in tree")


def test_initial_list_and_select_prompt() -> None:
    client = make_client()
    payload = client.post("/api/sessions", json={"path": "/"}).json()
    tree = payload["tree"]
    for project_id in ("p1", "p2", "p3", "p4"):
        find(tree, f"key-project-{project_id}")
    assert "Select a project to edit it." in texts(tree)


def test_search_empty_state_and_recovery() -> None:
    client = make_client()
    payload = client.post("/api/sessions", json={"path": "/"}).json()
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_json(
            {"type": "event", "element_id": "key-search", "event": "change", "value": "zzz"}
        )
        reply = ws.receive_json()
        assert any("No projects match 'zzz'" in text for text in texts(reply["tree"]))
        ws.send_json({"type": "event", "element_id": "key-search", "event": "change", "value": ""})
        reply = ws.receive_json()
        find(reply["tree"], "key-project-p1")  # list is back


def test_select_validation_error_then_successful_save() -> None:
    client = make_client()
    payload = client.post("/api/sessions", json={"path": "/"}).json()
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_json({"type": "event", "element_id": "key-project-p2", "event": "click"})
        reply = ws.receive_json()
        assert find(reply["tree"], "key-name-p2")["props"]["value"] == "Field notes"

        # Deterministic validation error: empty required name.
        ws.send_json(
            {
                "type": "event",
                "element_id": "key-save",
                "event": "submit",
                "values": {"key-name-p2": "   ", "key-status-p2": "In review"},
            }
        )
        reply = ws.receive_json()
        assert find(reply["tree"], "key-name-p2")["props"]["error"] == "This field is required"
        assert not any(text.startswith("Saved ") for text in texts(reply["tree"]))

        # Valid save: toast effect, saved line, list label updated.
        ws.send_json(
            {
                "type": "event",
                "element_id": "key-save",
                "event": "submit",
                "values": {"key-name-p2": "Field notes v2", "key-status-p2": "Active"},
            }
        )
        reply = ws.receive_json()
        assert reply["effects"] == [
            {"type": "toast", "message": "Project saved.", "variant": "success"}
        ]
        assert "Saved Field notes v2 (Active)." in texts(reply["tree"])
        assert find(reply["tree"], "key-project-p2")["props"]["label"] == (
            "Field notes v2 — Active"
        )


def test_delayed_save_fixture_is_repeatable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ZOLVANE_INBOX_SAVE_DELAY", "0.3")
    client = make_client()
    payload = client.post("/api/sessions", json={"path": "/"}).json()
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_json({"type": "event", "element_id": "key-project-p1", "event": "click"})
        ws.receive_json()
        start = time.monotonic()
        ws.send_json(
            {
                "type": "event",
                "element_id": "key-save",
                "event": "submit",
                "values": {"key-name-p1": "Revenue dashboard", "key-status-p1": "Active"},
            }
        )
        reply = ws.receive_json()
        assert time.monotonic() - start >= 0.3
        assert "Saved Revenue dashboard (Active)." in texts(reply["tree"])


def test_edits_are_session_local() -> None:
    client = make_client()
    first = client.post("/api/sessions", json={"path": "/"}).json()
    with client.websocket_connect(f"/ws/{first['session_id']}") as ws:
        ws.send_json({"type": "event", "element_id": "key-project-p1", "event": "click"})
        ws.receive_json()
        ws.send_json(
            {
                "type": "event",
                "element_id": "key-save",
                "event": "submit",
                "values": {"key-name-p1": "Renamed in session one", "key-status-p1": "Draft"},
            }
        )
        ws.receive_json()
    second = client.post("/api/sessions", json={"path": "/"}).json()
    assert find(second["tree"], "key-project-p1")["props"]["label"] == (
        "Revenue dashboard — Active"
    )
