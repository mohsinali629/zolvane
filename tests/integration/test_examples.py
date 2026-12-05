"""Every example app loads and builds its initial tree (Phase 7).

Parametrised over ``examples/*.py``: each file is imported through
the CLI's own loader, served via ``create_app``, and must answer a
session creation with a non-empty UI tree. An example that stops
importing or building its first page fails the suite — the gallery
is documentation too (ADR 0010).
"""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
from starlette.testclient import TestClient

import zolvane as ui
from zolvane.cli import load_app
from zolvane.server import create_app

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "examples"
EXAMPLE_FILES = sorted(EXAMPLES_DIR.glob("*.py"))


def load_example_module(stem: str) -> ModuleType:
    """Import an example file as a module (examples are not a package)."""
    spec = importlib.util.spec_from_file_location(
        f"zolvane_example_{stem}", EXAMPLES_DIR / f"{stem}.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("example", EXAMPLE_FILES, ids=[path.stem for path in EXAMPLE_FILES])
def test_example_builds_initial_tree(example: Path) -> None:
    app = load_app(example)
    assert isinstance(app, ui.App)
    client = TestClient(create_app(app))
    response = client.post("/api/sessions", json={"path": "/"})
    assert response.status_code == 200
    payload = response.json()
    tree = payload["tree"]
    assert tree["type"] == "page"
    assert tree["children"], f"{example.name} rendered an empty page"


def test_ai_chat_canned_reply_matches_whole_words() -> None:
    """ai_chat's canned replies match keywords as whole words.

    Regression test: the original substring matching returned the
    greeting for any prompt containing "hi"/"hey" as a substring —
    "Which planet…?", "What do they think…?", "…architecture".
    """
    canned_reply = load_example_module("ai_chat").canned_reply
    greeting = canned_reply("hello")
    assert greeting.startswith("Hello! I am a canned demo reply")
    for probe in (
        "Which planet is known as the Red Planet?",
        "What do they think about this?",
        "Tell me about the architecture of the system",
    ):
        reply = canned_reply(probe)
        assert reply != greeting, probe
        assert reply.startswith("You wrote:"), probe
    for text in ("hi", "Hello there", "hey!"):
        assert canned_reply(text) == greeting, text
    # The other branches still match on whole words.
    assert canned_reply("How does streaming work?").startswith("Streaming works like this")
    assert canned_reply("What does it cost?").startswith("This demo has no pricing")


def test_ai_chat_empty_send_toasts_without_streaming() -> None:
    """Clicking Send with an empty prompt shows a toast and starts no
    stream (no stream key is consumed by the warning)."""
    app = load_app(EXAMPLES_DIR / "ai_chat.py")
    client = TestClient(create_app(app))
    payload = client.post("/api/sessions", json={"path": "/"}).json()
    with client.websocket_connect(f"/ws/{payload['session_id']}") as ws:
        ws.send_json({"type": "event", "element_id": "key-send", "event": "click"})
        reply = ws.receive_json()
    assert reply["type"] == "tree"
    assert reply["effects"] == [
        {
            "type": "toast",
            "message": "Type a message above first, then click Send.",
            "variant": "error",
        }
    ]

    # The live-reply region is still empty: nothing was streamed.
    def stream_texts(node: dict) -> list[str]:
        texts = [node["props"].get("text", "")] if node["type"] == "stream_output" else []
        for child in node.get("children", []):
            texts.extend(stream_texts(child))
        return texts

    assert stream_texts(reply["tree"]) == [""]
