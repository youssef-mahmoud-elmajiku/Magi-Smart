"""Ollama local LLM/VLM provider running inside Ubuntu WSL2."""

from __future__ import annotations

import json
import os
import re
import uuid
from typing import Any, Awaitable, Callable

import httpx

from magi_brain.llm.base import LLMProvider, LLMResponse, ToolCallRequest

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


def _extract_fallback_tool_calls(text: str) -> list[ToolCallRequest]:
    """Recover tool calls if a compact local model emits JSON in content."""
    candidates: list[str] = []
    for match in _JSON_BLOCK_RE.finditer(text):
        candidates.append(match.group(1))
    stripped = text.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        candidates.append(stripped)

    parsed_calls: list[ToolCallRequest] = []
    for raw_json in candidates:
        try:
            obj = json.loads(raw_json)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and "name" in obj and isinstance(
            obj.get("arguments"), dict
        ):
            parsed_calls.append(
                ToolCallRequest(
                    id=f"call_{uuid.uuid4().hex[:8]}",
                    name=str(obj["name"]),
                    arguments=dict(obj["arguments"]),
                )
            )
    return parsed_calls


class OllamaProvider(LLMProvider):
    """HTTP client for Ollama's /api/chat and /api/tags endpoints."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        default_model: str = "qwen2.5:3b",
        timeout_sec: float = 180.0,
        num_ctx: int = 2048,
        num_predict: int = 260,
        keep_alive: str = "60m",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.default_model = default_model
        self.timeout_sec = timeout_sec
        self.num_ctx = num_ctx
        self.num_predict = num_predict
        self.keep_alive = keep_alive

    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        model: str | None = None,
        temperature: float = 0.2,
        on_token: Callable[[str], Awaitable[None]] | None = None,
    ) -> LLMResponse:
        target_model = model or self.default_model
        use_stream = bool(on_token is not None and not tools)
        threads = max(2, min(8, os.cpu_count() or 4))
        payload: dict[str, Any] = {
            "model": target_model,
            "messages": messages,
            "stream": use_stream,
            "keep_alive": self.keep_alive,
            "options": {
                "temperature": temperature,
                "num_ctx": self.num_ctx,
                "num_predict": self.num_predict,
                "num_thread": threads,
            },
        }
        if tools:
            payload["tools"] = tools

        timeout = httpx.Timeout(connect=5.0, read=self.timeout_sec, write=30.0, pool=10.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            if use_stream and on_token is not None:
                chunks: list[str] = []
                last_data: dict[str, Any] = {}
                async with client.stream(
                    "POST", f"{self.base_url}/api/chat", json=payload
                ) as resp:
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if not line:
                            continue
                        try:
                            chunk = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        last_data = chunk
                        tok = str((chunk.get("message") or {}).get("content") or "")
                        if tok:
                            chunks.append(tok)
                            await on_token(tok)
                return LLMResponse(
                    text="".join(chunks),
                    tool_calls=[],
                    model=target_model,
                    raw=last_data,
                )

            resp = await client.post(f"{self.base_url}/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()

        message = data.get("message") or {}
        content = str(message.get("content") or "")
        raw_calls = message.get("tool_calls") or []
        tool_calls: list[ToolCallRequest] = []

        for idx, tc in enumerate(raw_calls):
            fn = tc.get("function") or {}
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            tool_calls.append(
                ToolCallRequest(
                    id=str(tc.get("id") or f"call_{idx}_{uuid.uuid4().hex[:6]}"),
                    name=str(fn.get("name") or ""),
                    arguments=dict(args),
                )
            )

        if not tool_calls and content and tools:
            tool_calls = _extract_fallback_tool_calls(content)
            if tool_calls:
                content = ""

        return LLMResponse(
            text=content,
            tool_calls=tool_calls,
            model=target_model,
            raw=data,
        )

    async def warmup(self, model: str | None = None) -> bool:
        """Preload the model in Ollama memory with matching num_ctx so first prompt is fast."""
        target = model or self.default_model
        threads = max(2, min(8, os.cpu_count() or 4))
        try:
            async with httpx.AsyncClient(timeout=180.0) as client:
                resp = await client.post(
                    f"{self.base_url}/api/generate",
                    json={
                        "model": target,
                        "prompt": "",
                        "keep_alive": self.keep_alive,
                        "options": {"num_ctx": self.num_ctx, "num_thread": threads},
                    },
                )
                return resp.status_code == 200
        except Exception:
            return False

    async def health(self) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                resp = await client.get(f"{self.base_url}/api/tags")
                resp.raise_for_status()
                models = [m.get("name") for m in resp.json().get("models", [])]
            return {"ok": True, "url": self.base_url, "models": models}
        except Exception as exc:
            return {"ok": False, "url": self.base_url, "models": [], "error": str(exc)}
