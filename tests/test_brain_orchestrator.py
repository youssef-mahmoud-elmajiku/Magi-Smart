"""Tests for Magi Brain orchestrator, memory store, confirmation flow, and web research."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest

from magi_shared.safety import SafetyPolicy
from magi_brain.llm.base import LLMResponse, ToolCallRequest
from magi_brain.memory.store import MemoryStore
from magi_brain.orchestrator.planner import AgentOrchestrator
from magi_brain.research.web_search import web_search as run_web_search


class _StubRouter:
    def __init__(self, responses: list[LLMResponse]) -> None:
        self._responses = list(responses)
        self.calls: list[list[dict[str, Any]]] = []

    async def chat(self, messages: list[dict[str, Any]], **_kwargs: Any) -> LLMResponse:
        self.calls.append(messages)
        return self._responses.pop(0)


@pytest.mark.asyncio
async def test_orchestrator_multi_step_tool_loop_and_audit(tmp_path: Path) -> None:
    db = MemoryStore(tmp_path / "magi.db")
    router = _StubRouter(
        [
            LLMResponse(
                tool_calls=[
                    ToolCallRequest(
                        id="c1", name="create_file", arguments={"path": "~/a.txt", "content": "hi"}
                    )
                ]
            ),
            LLMResponse(text="تم إنشاء الملف بنجاح."),
        ]
    )
    orch = AgentOrchestrator(
        router=router,  # type: ignore[arg-type]
        memory=db,
        safety_policy=SafetyPolicy(),
        max_steps=5,
    )

    executed: list[tuple[str, dict[str, Any]]] = []

    async def fake_win(name: str, args: dict[str, Any]) -> dict[str, Any]:
        executed.append((name, args))
        return {"ok": True, "message": "created"}

    async def fake_confirm(_n: str, _a: dict[str, Any], _d: Any) -> bool:
        return True

    reply = await orch.handle_command(
        task_id="t1",
        user_text="انشئ ملف باسم a.txt واكتب بداخله hi",
        source="text",
        abort_event=asyncio.Event(),
        on_status=lambda _s, _d: asyncio.sleep(0),
        on_token=lambda _t: asyncio.sleep(0),
        call_windows_tool=fake_win,
        request_confirmation=fake_confirm,
    )

    assert "تم إنشاء الملف" in reply
    assert executed == [("create_file", {"path": "~/a.txt", "content": "hi"})]
    tasks = db.list_tasks()
    assert len(tasks) == 1 and tasks[0]["status"] == "completed"
    logs = db.list_audit_logs()
    assert len(logs) == 1 and logs[0]["tool_name"] == "create_file" and logs[0]["success"] is True


@pytest.mark.asyncio
async def test_orchestrator_critical_confirmation_rejection(tmp_path: Path) -> None:
    db = MemoryStore(tmp_path / "magi.db")
    router = _StubRouter(
        [
            LLMResponse(
                tool_calls=[
                    ToolCallRequest(id="c1", name="delete_path", arguments={"path": "C:/important.txt"})
                ]
            ),
            LLMResponse(text="تم إلغاء الحذف بناءً على رفضك."),
        ]
    )
    orch = AgentOrchestrator(
        router=router,  # type: ignore[arg-type]
        memory=db,
        safety_policy=SafetyPolicy(confirm_critical=True),
    )

    win_called = False

    async def fake_win(_name: str, _args: dict[str, Any]) -> dict[str, Any]:
        nonlocal win_called
        win_called = True
        return {"ok": True}

    async def reject_confirm(_n: str, _a: dict[str, Any], _d: Any) -> bool:
        return False

    reply = await orch.handle_command(
        task_id="t2",
        user_text="احذف ملف important.txt",
        source="text",
        abort_event=asyncio.Event(),
        on_status=lambda _s, _d: asyncio.sleep(0),
        on_token=lambda _t: asyncio.sleep(0),
        call_windows_tool=fake_win,
        request_confirmation=reject_confirm,
    )

    assert win_called is False
    assert "إلغاء" in reply
    logs = db.list_audit_logs()
    assert logs[0]["approved"] is False


@pytest.mark.asyncio
async def test_memory_macros_and_web_search_parsing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = MemoryStore(tmp_path / "magi.db")
    db.save_macro(
        name="وضع الشغل",
        triggers=["شغل مود العمل", "work mode"],
        steps=[{"tool": "open_app", "arguments": {"query": "vscode"}}],
    )
    found = db.find_macro("work mode")
    assert found is not None and found["name"] == "وضع الشغل"

    sample_html = """
    <html><body>
      <div class="result">
        <a class="result__a" href="/l/?uddg=https%3A%2F%2Fexample.com%2Fmagi">Magi Docs</a>
        <div class="result__snippet">Desktop AI Agent guide</div>
      </div>
    </body></html>
    """

    class FakeClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> "FakeClient":
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def post(self, _url: str, data: dict[str, Any]) -> httpx.Response:
            return httpx.Response(200, text=sample_html, request=httpx.Request("POST", _url))

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    res = await run_web_search("Magi")
    assert res["ok"] is True
    assert res["results"][0]["url"] == "https://example.com/magi"
    assert res["results"][0]["title"] == "Magi Docs"


def test_bing_url_decoding_and_tool_attachment() -> None:
    from magi_brain.research.web_search import _decode_bing_url, _parse_bing_html
    from magi_shared.tools_spec import should_attach_tools

    encoded = "https://www.bing.com/ck/a?!&&u=a1aHR0cHM6Ly9leGFtcGxlLmNvbS90ZXN0&ntb=1"
    assert _decode_bing_url(encoded) == "https://example.com/test"

    html = f'<ul><li class="b_algo"><h2><a href="{encoded}">Test Title</a></h2><div class="b_caption"><p>Snippet here</p></div></li></ul>'
    parsed = _parse_bing_html(html, 5)
    assert len(parsed) == 1
    assert parsed[0]["url"] == "https://example.com/test"
    assert parsed[0]["title"] == "Test Title"

    assert should_attach_tools("ما هي عاصمة مصر") is False
    assert should_attach_tools("افتح كروم وشغل اليوتيوب") is True


@pytest.mark.asyncio
async def test_orchestrator_uses_conversation_history(tmp_path: Path) -> None:
    db = MemoryStore(tmp_path / "magi_hist.db")
    router = _StubRouter([LLMResponse(text="القاهرة هي عاصمة مصر.")])
    orch = AgentOrchestrator(
        router=router,  # type: ignore[arg-type]
        memory=db,
        safety_policy=SafetyPolicy(),
        identity={"creator_ar": "يوسف محمود (ELMajiku Code)"},
    )
    reply = await orch.handle_command(
        task_id="th1",
        user_text="ما هي عاصمة مصر",
        source="text",
        abort_event=asyncio.Event(),
        on_status=lambda _s, _d: asyncio.sleep(0),
        on_token=lambda _t: asyncio.sleep(0),
        call_windows_tool=lambda _n, _a: asyncio.sleep(0, result={"ok": True}),
        request_confirmation=lambda _n, _a, _d: asyncio.sleep(0, result=True),
        history=[{"role": "user", "content": "اسمي يوسف"}, {"role": "assistant", "content": "أهلاً يا يوسف"}],
    )
    assert "القاهرة" in reply
    sent_messages = router.calls[0]
    assert any(m.get("content") == "اسمي يوسف" for m in sent_messages)
    assert "يوسف محمود" in sent_messages[0]["content"]


def test_stt_wav_decode_and_wake_word_parsing() -> None:
    import io
    import math
    import struct
    import wave
    from magi_brain.main import extract_wake_command
    from magi_brain.voice.stt import wav_bytes_to_float32_mono

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        samples = [int(5000 * math.sin(2 * math.pi * 440 * i / 16000)) for i in range(4000)]
        wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))

    arr, rms, peak = wav_bytes_to_float32_mono(buf.getvalue())
    assert len(arr) == 4000
    assert rms > 1000.0 and peak > 4000

    assert extract_wake_command("يا زين") == (True, "")
    assert extract_wake_command("يا زين افتح كروم") == (True, "افتح كروم")
    assert extract_wake_command("hey zayn open notepad") == (True, "open notepad")
    assert extract_wake_command("يا ماجي") == (False, "")
    assert extract_wake_command("الطقس النهاردة") == (False, "")
