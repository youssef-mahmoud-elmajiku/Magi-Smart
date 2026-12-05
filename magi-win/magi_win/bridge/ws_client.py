"""Threaded WebSocket bridge client connecting Windows UI/Executor to Ubuntu Brain."""

from __future__ import annotations

import asyncio
import json
import threading
import urllib.request
from typing import Any, Callable

import websockets

from magi_shared.protocol import MessageType, make_message, parse_message
from magi_win.executor.dispatcher import WindowsExecutor


class BrainBridgeClient:
    """Runs an asyncio WebSocket client on a background thread with auto-reconnect."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        token: str,
        executor: WindowsExecutor,
        on_connected: Callable[[bool, str], None] | None = None,
        on_status: Callable[[str, str], None] | None = None,
        on_token: Callable[[str], None] | None = None,
        on_response: Callable[[str, str], None] | None = None,
        on_voice_response: Callable[[dict[str, Any]], None] | None = None,
        on_confirm_request: Callable[[str, dict[str, Any]], None] | None = None,
        on_response_meta: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.token = token
        self.executor = executor

        self.on_connected = on_connected
        self.on_status = on_status
        self.on_token = on_token
        self.on_response = on_response
        self.on_voice_response = on_voice_response
        self.on_confirm_request = on_confirm_request
        self.on_response_meta = on_response_meta

        self._loop: asyncio.AbstractEventLoop | None = None
        self._ws: Any = None
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._pending_confirm_details: dict[str, tuple[str, dict[str, Any]]] = {}
        self._approved_calls: list[tuple[str, dict[str, Any]]] = []

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_thread, name="MagiBridgeClient", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._loop and self._ws:
            asyncio.run_coroutine_threadsafe(self._ws.close(), self._loop)

    def send_command(self, text: str, speak: bool = False) -> None:
        self._enqueue(
            make_message(MessageType.USER_COMMAND, {"text": text, "speak": speak})
        )

    def send_voice_audio(
        self,
        audio_base64: str,
        speak: bool = True,
        *,
        wake_check: bool = False,
        keep_listening: bool = False,
    ) -> bool:
        return self._enqueue(
            make_message(
                MessageType.VOICE_AUDIO,
                {
                    "audio_base64": audio_base64,
                    "speak": speak,
                    "wake_check": wake_check,
                    "keep_listening": keep_listening,
                },
            )
        )

    def send_confirm_response(self, call_id: str, approved: bool) -> None:
        details = self._pending_confirm_details.pop(call_id, None)
        if approved and details is not None:
            self._approved_calls.append(details)
        self._enqueue(
            make_message(
                MessageType.CONFIRM_RESPONSE,
                {"call_id": call_id, "approved": approved},
            )
        )

    def send_abort(self) -> None:
        self.executor.safety_gate.kill_switch.trigger()
        self._enqueue(make_message(MessageType.ABORT_TASK, {}))

    def fetch_http_json(self, path: str) -> dict[str, Any]:
        req = urllib.request.Request(
            f"http://{self.host}:{self.port}{path}",
            headers={"X-Magi-Token": self.token},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def post_http_json(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            f"http://{self.host}:{self.port}{path}",
            data=data,
            method="POST",
            headers={
                "X-Magi-Token": self.token,
                "Content-Type": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _enqueue(self, msg: Any) -> bool:
        if self._loop and self._ws:
            asyncio.run_coroutine_threadsafe(self._ws.send(msg.to_json()), self._loop)
            return True
        return False

    def _run_thread(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._connect_loop())

    async def _connect_loop(self) -> None:
        uri = f"ws://{self.host}:{self.port}/ws"
        while not self._stop_event.is_set():
            try:
                async with websockets.connect(uri, max_size=20 * 1024 * 1024) as ws:
                    self._ws = ws
                    await ws.send(
                        make_message(MessageType.AUTH, {"token": self.token}).to_json()
                    )
                    auth_reply = parse_message(await ws.recv())
                    if auth_reply.type != MessageType.AUTH_OK.value:
                        if self.on_connected:
                            self.on_connected(False, "فشل التحقق من التوكن")
                        await asyncio.sleep(3.0)
                        continue

                    if self.on_connected:
                        mode = str(auth_reply.payload.get("llm_mode", "local"))
                        self.on_connected(True, f"متصل بـ Ubuntu Brain ({mode})")

                    async for raw in ws:
                        if self._stop_event.is_set():
                            break
                        msg = parse_message(raw)
                        await self._handle_brain_message(msg)
            except Exception as exc:
                self._ws = None
                if self.on_connected:
                    self.on_connected(False, f"في انتظار العقل... ({exc})")
                await asyncio.sleep(2.0)

    async def _handle_brain_message(self, msg: Any) -> None:
        mtype = msg.type
        payload = msg.payload

        if mtype == MessageType.STATUS_UPDATE.value and self.on_status:
            self.on_status(
                str(payload.get("state", "")), str(payload.get("detail", ""))
            )
        elif mtype == MessageType.STREAM_TOKEN.value and self.on_token:
            self.on_token(str(payload.get("token", "")))
        elif mtype == MessageType.ASSISTANT_RESPONSE.value:
            if self.on_response_meta:
                self.on_response_meta(payload)
            if self.on_response:
                self.on_response(
                    str(payload.get("text", "")), str(payload.get("user_text", ""))
                )
        elif mtype == MessageType.VOICE_RESPONSE.value and self.on_voice_response:
            self.on_voice_response(payload)
        elif mtype == MessageType.CONFIRM_REQUEST.value:
            tname = str(payload.get("tool_name") or "")
            targs = dict(payload.get("arguments") or {})
            self._pending_confirm_details[msg.id] = (tname, targs)
            if self.on_confirm_request:
                self.on_confirm_request(msg.id, payload)
            else:
                self.send_confirm_response(msg.id, False)
        elif mtype == MessageType.TOOL_CALL.value:
            tool_name = str(payload.get("tool_name") or "")
            args = dict(payload.get("arguments") or {})
            confirmed = False
            for idx, (app_name, app_args) in enumerate(self._approved_calls):
                if app_name == tool_name and app_args == args:
                    self._approved_calls.pop(idx)
                    confirmed = True
                    break
            result = await self.executor.execute(
                tool_name, args, already_confirmed=confirmed
            )
            reply = make_message(
                MessageType.TOOL_RESULT,
                {"call_id": msg.id, "result": result},
                task_id=msg.task_id,
            )
            if self._ws:
                await self._ws.send(reply.to_json())
        elif mtype == MessageType.ERROR.value and self.on_response:
            self.on_response(f"خطأ: {payload.get('error', '')}", "")
