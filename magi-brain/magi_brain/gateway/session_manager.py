"""WebSocket session manager bridging Windows executor callbacks and tasks."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import WebSocket

from magi_shared.protocol import MagiMessage, MessageType, make_message
from magi_shared.safety import SafetyDecision


class ClientSession:
    """Manages one authenticated Windows client connection and concurrent RPC futures."""

    def __init__(self, websocket: WebSocket) -> None:
        self.websocket = websocket
        self.pending_tools: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self.pending_confirms: dict[str, asyncio.Future[bool]] = {}
        self.active_task: asyncio.Task[Any] | None = None
        self.abort_event = asyncio.Event()
        self._send_lock = asyncio.Lock()
        self.history: list[dict[str, str]] = []

    def append_turn(self, user_text: str, assistant_text: str, max_messages: int = 8) -> None:
        if user_text:
            self.history.append({"role": "user", "content": user_text[:240]})
        if assistant_text:
            self.history.append({"role": "assistant", "content": assistant_text[:240]})
        if len(self.history) > max_messages:
            self.history = self.history[-max_messages:]

    async def send(self, msg: MagiMessage) -> None:
        async with self._send_lock:
            await self.websocket.send_text(msg.to_json())

    async def send_status(self, state: str, detail: str, task_id: str | None = None) -> None:
        await self.send(
            make_message(
                MessageType.STATUS_UPDATE,
                {"state": state, "detail": detail},
                task_id=task_id,
            )
        )

    async def call_windows_tool(
        self,
        tool_name: str,
        args: dict[str, Any],
        *,
        task_id: str | None = None,
        timeout_sec: float = 60.0,
    ) -> dict[str, Any]:
        """Dispatch a tool call to Windows and await its TOOL_RESULT reply."""
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        msg = make_message(
            MessageType.TOOL_CALL,
            {"tool_name": tool_name, "arguments": args},
            task_id=task_id,
        )
        self.pending_tools[msg.id] = fut
        try:
            await self.send(msg)
            return await asyncio.wait_for(fut, timeout=timeout_sec)
        except asyncio.TimeoutError:
            return {"ok": False, "error": f"Windows tool '{tool_name}' timed out."}
        finally:
            self.pending_tools.pop(msg.id, None)

    async def request_confirmation(
        self,
        tool_name: str,
        args: dict[str, Any],
        decision: SafetyDecision,
        *,
        task_id: str | None = None,
        timeout_sec: float = 120.0,
    ) -> bool:
        """Ask the Windows UI user to approve or reject a risky action."""
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[bool] = loop.create_future()
        msg = make_message(
            MessageType.CONFIRM_REQUEST,
            {
                "tool_name": tool_name,
                "arguments": args,
                "risk": decision.risk.value,
                "reason": decision.reason,
            },
            task_id=task_id,
        )
        self.pending_confirms[msg.id] = fut
        try:
            await self.send(msg)
            return await asyncio.wait_for(fut, timeout=timeout_sec)
        except asyncio.TimeoutError:
            return False
        finally:
            self.pending_confirms.pop(msg.id, None)

    def resolve_tool_result(self, call_id: str, result: dict[str, Any]) -> None:
        fut = self.pending_tools.get(call_id)
        if fut and not fut.done():
            fut.set_result(result)

    def resolve_confirm(self, call_id: str, approved: bool) -> None:
        fut = self.pending_confirms.get(call_id)
        if fut and not fut.done():
            fut.set_result(approved)

    def abort_current_task(self) -> None:
        self.abort_event.set()
        for fut in list(self.pending_tools.values()):
            if not fut.done():
                fut.set_result({"ok": False, "error": "Aborted by user."})
        for fut in list(self.pending_confirms.values()):
            if not fut.done():
                fut.set_result(False)
        if self.active_task and not self.active_task.done():
            self.active_task.cancel()
