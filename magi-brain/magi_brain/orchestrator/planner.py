"""Agent orchestrator connecting Fast-Path, LLM ReAct loop, safety, and tool dispatch."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Awaitable, Callable

from magi_shared.safety import SafetyDecision, SafetyPolicy, evaluate_tool_risk
from magi_shared.tools_spec import get_tool_spec, should_attach_tools, tools_for_prompt

from magi_brain.llm.router import ModelRouter
from magi_brain.memory.store import MemoryStore
from magi_brain.orchestrator.fast_path import match_fast_path_plan
from magi_brain.orchestrator.system_prompt import SYSTEM_PROMPT, build_system_prompt
from magi_brain.research.web_search import fetch_webpage, web_search

StatusCallback = Callable[[str, str], Awaitable[None]]
TokenCallback = Callable[[str], Awaitable[None]]
WinToolCallback = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]
ConfirmCallback = Callable[[str, dict[str, Any], SafetyDecision], Awaitable[bool]]


class AgentOrchestrator:
    """Executes user requests via Macros, Fast-Path, or multi-step LLM planning."""

    def __init__(
        self,
        *,
        router: ModelRouter,
        memory: MemoryStore,
        safety_policy: SafetyPolicy,
        max_steps: int = 10,
        identity: dict[str, Any] | None = None,
    ) -> None:
        self.router = router
        self.memory = memory
        self.safety_policy = safety_policy
        self.max_steps = max_steps
        self.identity = identity or {}

    async def handle_command(
        self,
        *,
        task_id: str,
        user_text: str,
        source: str,
        abort_event: asyncio.Event,
        on_status: StatusCallback,
        on_token: TokenCallback,
        call_windows_tool: WinToolCallback,
        request_confirmation: ConfirmCallback,
        history: list[dict[str, str]] | None = None,
        identity: dict[str, Any] | None = None,
    ) -> str:
        """Process a user request end-to-end and return the final assistant reply."""
        self.memory.create_task(user_text, source=source, task_id=task_id)
        active_identity = identity or self.identity
        try:
            # 1. Check user-defined macros first
            macro = self.memory.find_macro(user_text)
            if macro:
                await on_status("running", f"تشغيل الماكرو: {macro['name']}")
                reply = await self._execute_macro(
                    task_id=task_id,
                    macro=macro,
                    abort_event=abort_event,
                    call_windows_tool=call_windows_tool,
                    request_confirmation=request_confirmation,
                )
                self.memory.finish_task(task_id, "completed", reply)
                return reply

            # 2. Check deterministic Fast-Path (direct replies, single & compound commands)
            plan = match_fast_path_plan(user_text, identity=active_identity)
            if plan is not None:
                if plan.direct_reply is not None:
                    self.memory.finish_task(task_id, "completed", plan.direct_reply)
                    return plan.direct_reply

                step_replies: list[str] = []
                for step in plan.steps:
                    if abort_event.is_set():
                        break
                    await on_status("running", f"تنفيذ سريع: {step.tool_name}")
                    result = await self._dispatch_tool(
                        task_id=task_id,
                        tool_name=step.tool_name,
                        args=step.arguments,
                        abort_event=abort_event,
                        call_windows_tool=call_windows_tool,
                        request_confirmation=request_confirmation,
                    )
                    step_replies.append(
                        self._format_fast_reply(step.tool_name, step.summary_ar, result)
                    )
                reply = "\n".join(r for r in step_replies if r) or "تم التنفيذ."
                self.memory.finish_task(task_id, "completed", reply)
                return reply

            # 3. Full ReAct LLM tool-calling loop with conversation memory
            reply = await self._run_agent_loop(
                task_id=task_id,
                user_text=user_text,
                history=history or [],
                identity=active_identity,
                abort_event=abort_event,
                on_status=on_status,
                on_token=on_token,
                call_windows_tool=call_windows_tool,
                request_confirmation=request_confirmation,
            )
            status = "aborted" if abort_event.is_set() else "completed"
            self.memory.finish_task(task_id, status, reply)
            return reply
        except asyncio.CancelledError:
            self.memory.finish_task(task_id, "aborted", "تم إيقاف المهمة.")
            raise
        except Exception as exc:
            err = f"حدث خطأ أثناء تنفيذ الطلب: {exc}"
            self.memory.finish_task(task_id, "failed", err)
            return err

    async def _run_agent_loop(
        self,
        *,
        task_id: str,
        user_text: str,
        history: list[dict[str, str]],
        identity: dict[str, Any],
        abort_event: asyncio.Event,
        on_status: StatusCallback,
        on_token: TokenCallback,
        call_windows_tool: WinToolCallback,
        request_confirmation: ConfirmCallback,
    ) -> str:
        use_tools = should_attach_tools(user_text)
        sys_prompt = build_system_prompt(identity, include_tool_rules=use_tools)
        messages: list[dict[str, Any]] = [{"role": "system", "content": sys_prompt}]
        for turn in history[-6:]:
            role = turn.get("role")
            content = turn.get("content")
            if role in {"user", "assistant"} and content:
                messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": user_text})

        tool_schemas = tools_for_prompt(user_text, max_tools=7) if use_tools else None

        for step in range(1, self.max_steps + 1):
            if abort_event.is_set():
                return "تم إيقاف المهمة بناءً على طلبك."

            await on_status("thinking", f"جاري التفكير... (خطوة {step})")
            streamed = False

            async def _forward_token(tok: str) -> None:
                nonlocal streamed
                streamed = True
                await on_token(tok)

            try:
                response = await self.router.chat(
                    messages,
                    tools=tool_schemas,
                    on_token=_forward_token if not tool_schemas else None,
                )
            except Exception as exc:
                return (
                    f"تعذّر الاتصال بنموذج الذكاء الاصطناعي ({exc}). "
                    "تأكد من تشغيل Ollama داخل Ubuntu أو ضبط مزود سحابي في الإعدادات."
                )

            if not response.tool_calls:
                final_text = response.text.strip() or "تم تنفيذ الطلب."
                if not streamed:
                    await on_token(final_text)
                return final_text

            assistant_msg: dict[str, Any] = {
                "role": "assistant",
                "content": response.text or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.name, "arguments": tc.arguments},
                    }
                    for tc in response.tool_calls
                ],
            }
            messages.append(assistant_msg)

            for tc in response.tool_calls:
                if abort_event.is_set():
                    return "تم إيقاف المهمة."
                await on_status("executing", f"تنفيذ الأداة: {tc.name}")
                result = await self._dispatch_tool(
                    task_id=task_id,
                    tool_name=tc.name,
                    args=tc.arguments,
                    abort_event=abort_event,
                    call_windows_tool=call_windows_tool,
                    request_confirmation=request_confirmation,
                )

                compact_result = dict(result)
                image_b64 = compact_result.pop("screenshot_base64", None)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "name": tc.name,
                        "content": json.dumps(compact_result, ensure_ascii=False)[:3000],
                    }
                )
                if image_b64 and not compact_result.get("elements"):
                    messages.append(
                        {
                            "role": "user",
                            "content": "لقطة الشاشة الحالية مرفقة لتحديد العنصر المطلوب.",
                            "images": [image_b64],
                        }
                    )

            # After tools executed, allow final summary streaming cleanly if needed
            if step == self.max_steps - 1:
                tool_schemas = None

        return "وصلت للحد الأقصى للخطوات لهذه المهمة. يمكنك المتابعة بأمر أكثر تحديداً."

    async def _execute_macro(
        self,
        *,
        task_id: str,
        macro: dict[str, Any],
        abort_event: asyncio.Event,
        call_windows_tool: WinToolCallback,
        request_confirmation: ConfirmCallback,
    ) -> str:
        outputs: list[str] = []
        for step in macro.get("steps", []):
            if abort_event.is_set():
                return "تم إيقاف الماكرو."
            tname = str(step.get("tool") or "")
            targs = dict(step.get("arguments") or {})
            res = await self._dispatch_tool(
                task_id=task_id,
                tool_name=tname,
                args=targs,
                abort_event=abort_event,
                call_windows_tool=call_windows_tool,
                request_confirmation=request_confirmation,
            )
            outputs.append(f"{tname}: {'OK' if res.get('ok') else res.get('error')}")
        return f"تم تنفيذ الماكرو '{macro['name']}':\n" + "\n".join(outputs)

    async def _dispatch_tool(
        self,
        *,
        task_id: str,
        tool_name: str,
        args: dict[str, Any],
        abort_event: asyncio.Event,
        call_windows_tool: WinToolCallback,
        request_confirmation: ConfirmCallback,
    ) -> dict[str, Any]:
        if abort_event.is_set():
            return {"ok": False, "error": "Task aborted."}

        spec = get_tool_spec(tool_name)
        if spec is None:
            return {"ok": False, "error": f"Unknown tool '{tool_name}'."}

        decision = evaluate_tool_risk(tool_name, args, self.safety_policy)
        if not decision.allowed:
            self.memory.log_tool_call(
                task_id=task_id,
                tool_name=tool_name,
                args=args,
                risk_level=decision.risk.value,
                approved=False,
                success=False,
                output_summary=decision.reason,
            )
            return {"ok": False, "blocked": True, "error": decision.reason}

        approved = True
        if decision.requires_confirmation:
            approved = await request_confirmation(tool_name, args, decision)
            if not approved:
                self.memory.log_tool_call(
                    task_id=task_id,
                    tool_name=tool_name,
                    args=args,
                    risk_level=decision.risk.value,
                    approved=False,
                    success=False,
                    output_summary="User declined confirmation.",
                )
                return {
                    "ok": False,
                    "cancelled": True,
                    "error": "تم إلغاء الإجراء لعدم موافقة المستخدم.",
                }

        if spec.target == "ubuntu":
            result = await self._run_ubuntu_tool(
                task_id=task_id,
                tool_name=tool_name,
                args=args,
                abort_event=abort_event,
                call_windows_tool=call_windows_tool,
                request_confirmation=request_confirmation,
            )
        else:
            result = await call_windows_tool(tool_name, args)

        summary = str(result.get("message") or result.get("error") or result)[:500]
        self.memory.log_tool_call(
            task_id=task_id,
            tool_name=tool_name,
            args=args,
            risk_level=decision.risk.value,
            approved=approved,
            success=bool(result.get("ok")),
            output_summary=summary,
        )
        return result

    async def _run_ubuntu_tool(
        self,
        *,
        task_id: str,
        tool_name: str,
        args: dict[str, Any],
        abort_event: asyncio.Event,
        call_windows_tool: WinToolCallback,
        request_confirmation: ConfirmCallback,
    ) -> dict[str, Any]:
        if tool_name == "web_search":
            return await web_search(
                query=str(args.get("query") or ""),
                max_results=int(args.get("max_results", 5)),
            )
        if tool_name == "fetch_webpage":
            return await fetch_webpage(
                url=str(args.get("url") or ""),
                max_chars=int(args.get("max_chars", 8000)),
            )
        if tool_name == "save_macro":
            saved = self.memory.save_macro(
                name=str(args.get("name") or ""),
                triggers=[str(t) for t in args.get("triggers") or []],
                steps=list(args.get("steps") or []),
            )
            return {"ok": True, "macro": saved, "message": f"Saved macro '{saved['name']}'."}
        if tool_name == "run_macro":
            macro = self.memory.find_macro(str(args.get("name") or ""))
            if not macro:
                return {"ok": False, "error": "Macro not found."}
            text = await self._execute_macro(
                task_id=task_id,
                macro=macro,
                abort_event=abort_event,
                call_windows_tool=call_windows_tool,
                request_confirmation=request_confirmation,
            )
            return {"ok": True, "message": text}
        return {"ok": False, "error": f"Unsupported Ubuntu tool '{tool_name}'."}

    @staticmethod
    def _format_fast_reply(
        tool_name: str, summary_ar: str, result: dict[str, Any]
    ) -> str:
        if not result.get("ok"):
            return f"تعذّر التنفيذ: {result.get('error', 'خطأ غير معروف')}"

        if tool_name == "web_search":
            items = result.get("results") or []
            if not items:
                return "لم أجد نتائج مطابقة على الإنترنت."
            lines = [f"نتائج البحث عن: {result.get('query', '')}"]
            for idx, item in enumerate(items, 1):
                lines.append(f"{idx}. {item['title']}\n   {item['url']}\n   {item['snippet']}")
            return "\n".join(lines)

        if tool_name == "search_local_files":
            files = result.get("matches") or []
            if not files:
                return "لم أجد ملفات مطابقة على الجهاز."
            lines = ["الملفات التي تم العثور عليها:"]
            lines.extend(f"- {f}" for f in files[:15])
            return "\n".join(lines)

        if tool_name == "get_system_status":
            return (
                f"حالة الجهاز:\n"
                f"- المعالج: {result.get('cpu_percent', '?')}%\n"
                f"- الرام المستخدمة: {result.get('ram_used_gb', '?')} / {result.get('ram_total_gb', '?')} GB ({result.get('ram_percent', '?')}%)\n"
                f"- النافذة النشطة: {result.get('active_window', 'غير متاح')}"
            )

        if tool_name == "set_audio_device" and result.get("devices") and not result.get("switched_to"):
            devs = result.get("devices") or []
            lines = ["أجهزة الصوت المتاحة:"]
            lines.extend(f"- {d['name']}{' (الحالي)' if d.get('default') else ''}" for d in devs)
            return "\n".join(lines)

        msg = result.get("message")
        return str(msg) if msg else summary_ar
