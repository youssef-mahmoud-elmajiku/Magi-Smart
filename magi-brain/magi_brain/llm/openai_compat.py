"""OpenAI-compatible cloud LLM provider (supports Groq, Gemini OpenAI-Compat, OpenAI, OpenRouter)."""

from __future__ import annotations

import json
import os
import uuid
from typing import Any

import httpx

from magi_brain.llm.base import LLMProvider, LLMResponse, ToolCallRequest


class OpenAICompatProvider(LLMProvider):
    """Adapter for Groq, Gemini OpenAI-compat, OpenAI, OpenRouter, or vLLM endpoints."""

    def __init__(
        self,
        *,
        base_url: str = "https://api.groq.com/openai/v1",
        default_model: str = "llama-3.3-70b-versatile",
        api_key_env: str = "MAGI_CLOUD_API_KEY",
        api_key: str | None = None,
        timeout_sec: float = 45.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.default_model = default_model
        self.api_key_env = api_key_env
        self._explicit_key = (api_key or "").strip()
        self.timeout_sec = timeout_sec

    def _api_key(self) -> str:
        if self._explicit_key:
            return self._explicit_key
        candidates = [self.api_key_env, "MAGI_CLOUD_API_KEY"]
        low_url = self.base_url.lower()
        if "groq.com" in low_url:
            candidates.insert(0, "GROQ_API_KEY")
        elif "generativelanguage.googleapis.com" in low_url:
            candidates.insert(0, "GEMINI_API_KEY")
        elif "openai.com" in low_url:
            candidates.insert(0, "OPENAI_API_KEY")
        elif "openrouter.ai" in low_url:
            candidates.insert(0, "OPENROUTER_API_KEY")
        for env_name in candidates:
            val = os.environ.get(env_name, "").strip()
            if val:
                return val
        return ""

    def has_configured_key(self) -> bool:
        return bool(self._api_key())

    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        model: str | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        key = self._api_key()
        if not key:
            raise RuntimeError(
                f"Cloud API key is not configured (set API key in Settings or env {self.api_key_env})."
            )

        target_model = model or self.default_model
        payload: dict[str, Any] = {
            "model": target_model,
            "messages": messages,
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = tools

        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
            resp = await client.post(
                f"{self.base_url}/chat/completions", json=payload, headers=headers
            )
            resp.raise_for_status()
            data = resp.json()

        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        content = str(message.get("content") or "")
        tool_calls: list[ToolCallRequest] = []
        for idx, tc in enumerate(message.get("tool_calls") or []):
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments") or "{}"
            try:
                parsed_args = (
                    json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                )
            except json.JSONDecodeError:
                parsed_args = {}
            tool_calls.append(
                ToolCallRequest(
                    id=str(tc.get("id") or f"call_{idx}_{uuid.uuid4().hex[:6]}"),
                    name=str(fn.get("name") or ""),
                    arguments=parsed_args,
                )
            )

        return LLMResponse(
            text=content,
            tool_calls=tool_calls,
            model=target_model,
            raw=data,
        )

    async def health(self) -> dict[str, Any]:
        configured = self.has_configured_key()
        return {
            "ok": configured,
            "base_url": self.base_url,
            "model": self.default_model,
            "configured": configured,
        }
