"""Unit tests: WebSocket event-message validation."""

import pytest

from zolvane.server import validate_event_message


def test_valid_click_message() -> None:
    message = validate_event_message({"type": "event", "element_id": "el-2", "event": "click"})
    assert message.element_id == "el-2"
    assert message.event == "click"
    assert message.value is None


def test_valid_change_message() -> None:
    message = validate_event_message(
        {"type": "event", "element_id": "el-1", "event": "change", "value": "Ada"}
    )
    assert message.value == "Ada"


@pytest.mark.parametrize(
    "payload",
    [
        None,
        "event",
        ["type", "event"],
        {},  # missing everything
        {"type": "tree", "element_id": "el-0", "event": "click"},  # wrong type
        {"type": "event", "event": "click"},  # missing element_id
        {"type": "event", "element_id": "", "event": "click"},  # empty element_id
        {"type": "event", "element_id": 3, "event": "click"},  # non-string id
        {"type": "event", "element_id": "el-0"},  # missing event
        {"type": "event", "element_id": "el-0", "event": "hover"},  # unknown event
        {"type": "event", "element_id": "el-0", "event": "change"},  # change needs value
        {"type": "event", "element_id": "el-0", "event": "change", "value": 42},
        {"type": "event", "element_id": "el-0", "event": "click", "value": {"x": 1}},
    ],
)
def test_invalid_messages_raise(payload: object) -> None:
    with pytest.raises(ValueError):
        validate_event_message(payload)
