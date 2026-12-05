"""LLM adapters and routing."""

from magi_brain.llm.base import LLMProvider, LLMResponse, ToolCallRequest
from magi_brain.llm.ollama_provider import OllamaProvider
from magi_brain.llm.openai_compat import OpenAICompatProvider
from magi_brain.llm.router import ModelRouter

__all__ = [
    "LLMProvider",
    "LLMResponse",
    "ToolCallRequest",
    "OllamaProvider",
    "OpenAICompatProvider",
    "ModelRouter",
]
