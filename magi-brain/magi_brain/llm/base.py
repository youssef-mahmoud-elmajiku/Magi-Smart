"""Abstract LLM provider contract for magi-brain."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolCallRequest:
    """Normalized tool call emitted by an LLM."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    """Unified chat completion output from local or cloud LLM providers."""

    text: str = ""
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    model: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


class LLMProvider(ABC):
    """Provider interface implemented by Ollama and OpenAI-compatible adapters."""

    @abstractmethod
    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        model: str | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        """Send a multi-turn conversation and return text and/or tool calls."""

    @abstractmethod
    async def health(self) -> dict[str, Any]:
        """Return provider reachability and available models."""
