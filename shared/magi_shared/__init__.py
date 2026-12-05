"""Shared contracts, tool registry, and safety policies for Magi."""

from magi_shared.protocol import (
    MessageType,
    MagiMessage,
    make_message,
    parse_message,
)
from magi_shared.safety import (
    RiskLevel,
    SafetyDecision,
    SafetyPolicy,
    evaluate_tool_risk,
    is_command_blocked,
)
from magi_shared.tools_spec import (
    TOOL_SPECS,
    ToolSpec,
    get_tool_spec,
    tools_as_ollama_schema,
)

__all__ = [
    "MessageType",
    "MagiMessage",
    "make_message",
    "parse_message",
    "RiskLevel",
    "SafetyDecision",
    "SafetyPolicy",
    "evaluate_tool_risk",
    "is_command_blocked",
    "TOOL_SPECS",
    "ToolSpec",
    "get_tool_spec",
    "tools_as_ollama_schema",
]
