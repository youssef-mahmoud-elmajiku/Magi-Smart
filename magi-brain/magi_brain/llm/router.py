"""LLM router between local Ubuntu Ollama and fast Cloud APIs (Groq, Gemini, OpenAI)."""

from __future__ import annotations

import os
from typing import Any, Awaitable, Callable

from magi_brain.llm.base import LLMProvider, LLMResponse
from magi_brain.llm.ollama_provider import OllamaProvider
from magi_brain.llm.openai_compat import OpenAICompatProvider


def _detect_env_cloud_defaults(cloud_cfg: dict[str, Any]) -> tuple[str, str, str]:
    """Auto-detect Groq/Gemini/OpenAI defaults if environment API keys are present."""
    base_url = str(cloud_cfg.get("base_url", "https://api.groq.com/openai/v1"))
    model = str(cloud_cfg.get("model", "llama-3.3-70b-versatile"))
    api_key_env = str(cloud_cfg.get("api_key_env", "MAGI_CLOUD_API_KEY"))

    explicit_key = str(cloud_cfg.get("api_key") or "").strip()
    if explicit_key or os.environ.get(api_key_env, "").strip():
        return base_url, model, api_key_env

    if os.environ.get("GROQ_API_KEY", "").strip():
        return "https://api.groq.com/openai/v1", "llama-3.3-70b-versatile", "GROQ_API_KEY"
    if os.environ.get("GEMINI_API_KEY", "").strip():
        return (
            "https://generativelanguage.googleapis.com/v1beta/openai",
            "gemini-2.5-flash",
            "GEMINI_API_KEY",
        )
    if os.environ.get("OPENAI_API_KEY", "").strip():
        return "https://api.openai.com/v1", "gpt-4o-mini", "OPENAI_API_KEY"
    return base_url, model, api_key_env


class ModelRouter:
    """Selects and invokes the appropriate LLM provider based on config and availability."""

    def __init__(self, llm_config: dict[str, Any]) -> None:
        self.config = llm_config
        self.ollama = OllamaProvider(
            base_url=str(llm_config.get("ollama_url", "http://127.0.0.1:11434")),
            default_model=str(llm_config.get("text_model", "qwen2.5:3b")),
            num_ctx=int(llm_config.get("num_ctx", 2048)),
            num_predict=int(llm_config.get("num_predict", 260)),
            keep_alive=str(llm_config.get("keep_alive", "2m")),
        )
        cloud_cfg = llm_config.get("cloud_fallback") or {}
        base_url, cloud_model, api_key_env = _detect_env_cloud_defaults(cloud_cfg)
        self.cloud = OpenAICompatProvider(
            base_url=base_url,
            default_model=cloud_model,
            api_key_env=api_key_env,
            api_key=cloud_cfg.get("api_key"),
        )

    def _active_providers(self, prefer_vision: bool = False) -> list[tuple[LLMProvider, str | None]]:
        mode = str(self.config.get("mode", "local")).lower()
        cloud_cfg = self.config.get("cloud_fallback") or {}
        cloud_enabled = bool(cloud_cfg.get("enabled", False))
        cloud_has_key = self.cloud.has_configured_key()
        local_model = (
            self.config.get("vision_model")
            if prefer_vision
            else self.config.get("text_model")
        )

        # If cloud API is enabled with a key (or explicit env key is provided without disabling cloud), prefer fast zero-RAM cloud inference
        if (mode == "cloud" and cloud_enabled) or (mode == "hybrid" and cloud_enabled and cloud_has_key):
            return [(self.cloud, self.cloud.default_model), (self.ollama, local_model)]
        if mode == "hybrid" and cloud_enabled:
            return [(self.ollama, local_model), (self.cloud, self.cloud.default_model)]
        if cloud_has_key and mode != "local":
            return [(self.cloud, self.cloud.default_model), (self.ollama, local_model)]
        return [(self.ollama, local_model)]

    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        prefer_vision: bool = False,
        on_token: Callable[[str], Awaitable[None]] | None = None,
    ) -> LLMResponse:
        temperature = float(self.config.get("temperature", 0.2))
        last_error: Exception | None = None
        for provider, model in self._active_providers(prefer_vision=prefer_vision):
            try:
                if isinstance(provider, OllamaProvider):
                    return await provider.chat(
                        messages,
                        tools=tools,
                        model=str(model) if model else None,
                        temperature=temperature,
                        on_token=on_token,
                    )
                return await provider.chat(
                    messages,
                    tools=tools,
                    model=str(model) if model else None,
                    temperature=temperature,
                )
            except Exception as exc:
                last_error = exc
        err_detail = (
            f"{type(last_error).__name__}: {last_error}" if last_error else "unknown error"
        )
        raise RuntimeError(f"All configured LLM providers failed ({err_detail})")

    async def health(self) -> dict[str, Any]:
        return {
            "mode": self.config.get("mode", "local"),
            "local": await self.ollama.health(),
            "cloud": await self.cloud.health(),
        }
