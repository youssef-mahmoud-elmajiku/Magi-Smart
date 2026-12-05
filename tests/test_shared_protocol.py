"""Tests for magi_shared protocol serialization and canonical tool schemas."""

from magi_shared.protocol import MessageType, make_message, parse_message
from magi_shared.tools_spec import TOOL_REGISTRY, tools_as_ollama_schema, tools_for_prompt


def test_message_roundtrip_arabic_utf8() -> None:
    msg = make_message(
        MessageType.USER_COMMAND,
        {"text": "افتح كروم وابحث عن أسعار الذهب", "speak": True},
        task_id="task_123",
    )
    raw = msg.to_json()
    parsed = parse_message(raw)
    assert parsed.type == "user_command"
    assert parsed.task_id == "task_123"
    assert parsed.payload["text"] == "افتح كروم وابحث عن أسعار الذهب"
    assert parsed.payload["speak"] is True


def test_tool_registry_and_ollama_schema() -> None:
    schemas = tools_as_ollama_schema()
    assert len(schemas) == len(TOOL_REGISTRY)
    names = {item["function"]["name"] for item in schemas}
    assert {"open_app", "create_file", "type_text", "observe_screen", "web_search"} <= names
    for item in schemas:
        assert item["type"] == "function"
        assert "parameters" in item["function"]


def test_tools_for_prompt_filters_compactly() -> None:
    filtered = tools_for_prompt("افتح كروم وشغل اليوتيوب")
    assert len(filtered) <= 12
    names = {item["function"]["name"] for item in filtered}
    assert {"open_app", "browser_open"} <= names
