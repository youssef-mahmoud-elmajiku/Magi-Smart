"""FastAPI + WebSocket entrypoint for magi-brain running in Ubuntu WSL2."""

from __future__ import annotations

import asyncio
import hmac
import re
import uuid
from typing import Any

from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect

from magi_shared.protocol import MagiMessage, MessageType, make_message, parse_message
from magi_shared.safety import SafetyPolicy

from magi_brain.config import get_bridge_token, load_config, save_user_config
from magi_brain.gateway.session_manager import ClientSession
from magi_brain.llm.router import ModelRouter
from magi_brain.memory.store import MemoryStore
from magi_brain.orchestrator.planner import AgentOrchestrator
from magi_brain.voice.stt import STTEngine
from magi_brain.voice.tts import TTSEngine

_WAKE_WORD_RE = re.compile(
    r"(?:^|[\s،,.!؟])(?:يا\s*)?(?:زين|زَين|زاين|زايين|zayn|zain|zein)(?=[\s،,.!؟]|$)",
    re.IGNORECASE,
)


def extract_wake_command(text: str) -> tuple[bool, str]:
    """Detect Zayn wake word and strip leading greetings/wake tokens to get command."""
    clean = (text or "").strip()
    if not clean or not _WAKE_WORD_RE.search(clean):
        return False, ""
    stripped = _WAKE_WORD_RE.sub(" ", clean)
    stripped = re.sub(
        r"^(?:[\s،,.!؟]+|(?:أهلاً|اهلا|مرحبا|لو\s+سمحت|من\s+فضلك|يا|hey|hi|hello)\b)+",
        "",
        stripped,
        flags=re.IGNORECASE,
    )
    stripped = re.sub(r"[\s،,.!؟]+$", "", stripped).strip()
    return True, stripped


def create_app(config: dict[str, Any] | None = None, token: str | None = None) -> FastAPI:
    """Build and configure the Magi Brain FastAPI application."""
    cfg = config or load_config()
    bridge_token = token or get_bridge_token()

    safety_cfg = cfg.get("safety") or {}
    safety_policy = SafetyPolicy(
        confirm_medium=bool(safety_cfg.get("confirm_medium", False)),
        confirm_critical=bool(safety_cfg.get("confirm_critical", True)),
        recycle_bin_by_default=bool(safety_cfg.get("recycle_bin_by_default", True)),
        allowed_write_roots=list(safety_cfg.get("allowed_write_roots") or []),
    )

    memory = MemoryStore(cfg.get("memory", {}).get("db_path", "~/.local/share/magi/magi_memory.db"))
    router = ModelRouter(cfg.get("llm") or {})
    orchestrator = AgentOrchestrator(
        router=router,
        memory=memory,
        safety_policy=safety_policy,
        max_steps=int(cfg.get("llm", {}).get("max_agent_steps", 6)),
        identity=dict(cfg.get("identity") or {}),
    )

    voice_cfg = cfg.get("voice") or {}
    stt = STTEngine(
        model_size=str(voice_cfg.get("stt_model", "small")),
        compute_type=str(voice_cfg.get("stt_compute_type", "int8")),
        language=str(voice_cfg.get("stt_language", "auto")),
    )
    tts = TTSEngine(voice_cfg)

    app = FastAPI(title="Magi Brain (Ubuntu WSL2)", version="0.2.0")
    app.state.config = cfg
    app.state.token = bridge_token
    app.state.memory = memory
    app.state.router = router
    app.state.orchestrator = orchestrator
    app.state.stt = stt
    app.state.tts = tts

    @app.on_event("startup")
    async def _warmup_llm() -> None:
        async def _warmup_seq() -> None:
            # Keep RAM lightweight: only load Whisper & fast TTS phrases at startup (Ollama loads on demand if needed)
            if app.state.stt.is_available():
                await asyncio.to_thread(app.state.stt.warmup)
            await app.state.tts.warmup_common_phrases()

        asyncio.create_task(_warmup_seq())

    def _safe_config_view(raw_cfg: dict[str, Any]) -> dict[str, Any]:
        import copy

        view = copy.deepcopy(raw_cfg)
        cloud = ((view.get("llm") or {}).get("cloud_fallback") or {})
        if isinstance(cloud, dict):
            has_key = bool(str(cloud.pop("api_key", "") or "").strip()) or app.state.router.cloud.has_configured_key()
            cloud["has_api_key"] = has_key
        return view

    def _verify_header(x_magi_token: str | None) -> None:
        if not x_magi_token or not hmac.compare_digest(x_magi_token, app.state.token):
            raise HTTPException(status_code=401, detail="Invalid bridge token")

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "ok": True,
            "service": "magi-brain",
            "llm": await app.state.router.health(),
            "voice": {
                "stt_available": app.state.stt.is_available(),
                "tts_available": app.state.tts.is_available(),
            },
        }

    @app.get("/api/history")
    async def history(x_magi_token: str | None = Header(default=None)) -> dict[str, Any]:
        _verify_header(x_magi_token)
        return {
            "tasks": app.state.memory.list_tasks(50),
            "audit": app.state.memory.list_audit_logs(100),
        }

    @app.get("/api/macros")
    async def macros(x_magi_token: str | None = Header(default=None)) -> dict[str, Any]:
        _verify_header(x_magi_token)
        return {"macros": app.state.memory.list_macros()}

    @app.get("/api/config")
    async def get_cfg(x_magi_token: str | None = Header(default=None)) -> dict[str, Any]:
        _verify_header(x_magi_token)
        return {"config": _safe_config_view(app.state.config)}

    @app.post("/api/config")
    async def update_cfg(
        updates: dict[str, Any],
        x_magi_token: str | None = Header(default=None),
    ) -> dict[str, Any]:
        _verify_header(x_magi_token)
        new_cfg = save_user_config(updates)
        app.state.config = new_cfg
        app.state.router = ModelRouter(new_cfg.get("llm") or {})
        app.state.orchestrator.router = app.state.router
        app.state.orchestrator.identity = dict(new_cfg.get("identity") or {})
        new_safety = new_cfg.get("safety") or {}
        app.state.orchestrator.safety_policy = SafetyPolicy(
            confirm_medium=bool(new_safety.get("confirm_medium", False)),
            confirm_critical=bool(new_safety.get("confirm_critical", True)),
            recycle_bin_by_default=bool(new_safety.get("recycle_bin_by_default", True)),
            allowed_write_roots=list(new_safety.get("allowed_write_roots") or []),
        )
        app.state.orchestrator.max_steps = int(
            (new_cfg.get("llm") or {}).get("max_agent_steps", 10)
        )
        app.state.tts = TTSEngine(new_cfg.get("voice") or {})
        return {"ok": True, "config": _safe_config_view(new_cfg)}

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        await websocket.accept()
        session = ClientSession(websocket)
        try:
            raw_auth = await asyncio.wait_for(websocket.receive_text(), timeout=10.0)
            auth_msg = parse_message(raw_auth)
            provided = str(auth_msg.payload.get("token") or "")
            if auth_msg.type != MessageType.AUTH.value or not hmac.compare_digest(
                provided, app.state.token
            ):
                await session.send(
                    make_message(MessageType.AUTH_ERROR, {"error": "Invalid token"})
                )
                await websocket.close(code=4001)
                return

            await session.send(
                make_message(
                    MessageType.AUTH_OK,
                    {"brain_version": "0.1.0", "llm_mode": app.state.config.get("llm", {}).get("mode", "local")},
                )
            )

            while True:
                raw = await websocket.receive_text()
                msg = parse_message(raw)

                if msg.type == MessageType.PING.value:
                    await session.send(make_message(MessageType.PONG, {}))
                    continue

                if msg.type == MessageType.TOOL_RESULT.value:
                    call_id = str(msg.payload.get("call_id") or msg.id)
                    session.resolve_tool_result(call_id, dict(msg.payload.get("result") or {}))
                    continue

                if msg.type == MessageType.CONFIRM_RESPONSE.value:
                    call_id = str(msg.payload.get("call_id") or msg.id)
                    approved = bool(msg.payload.get("approved", False))
                    session.resolve_confirm(call_id, approved)
                    continue

                if msg.type == MessageType.ABORT_TASK.value:
                    session.abort_current_task()
                    await session.send_status("aborted", "تم إيقاف المهمة الحالية.")
                    continue

                if msg.type in {MessageType.USER_COMMAND.value, MessageType.VOICE_AUDIO.value}:
                    is_wake_probe = (
                        msg.type == MessageType.VOICE_AUDIO.value
                        and bool(msg.payload.get("wake_check", False))
                    )
                    task_id = msg.task_id or uuid.uuid4().hex
                    if is_wake_probe:
                        if session.active_task and not session.active_task.done():
                            continue
                        session.abort_event = asyncio.Event()
                        session.active_task = asyncio.create_task(
                            _handle_user_turn(app, session, msg, task_id)
                        )
                    else:
                        session.abort_current_task()
                        session.abort_event = asyncio.Event()
                        session.active_task = asyncio.create_task(
                            _handle_user_turn(app, session, msg, task_id)
                        )

        except WebSocketDisconnect:
            session.abort_current_task()
        except Exception:
            session.abort_current_task()

    return app


async def _handle_user_turn(
    app: FastAPI, session: ClientSession, msg: MagiMessage, task_id: str
) -> None:
    def _bdbg(line: str) -> None:
        try:
            with open("/tmp/magi_brain_debug.log", "a", encoding="utf-8") as fh:
                fh.write(f"[{asyncio.get_event_loop().time():.2f}] {line}\n")
        except Exception:
            pass

    speak = bool(msg.payload.get("speak", app.state.config.get("voice", {}).get("speak_responses", True)))
    wake_check = bool(msg.payload.get("wake_check", False))
    enter_active_listen = bool(msg.payload.get("keep_listening", False))

    if msg.type == MessageType.VOICE_AUDIO.value:
        _bdbg(f"VOICE_AUDIO recv wake_check={wake_check} len={len(str(msg.payload.get('audio_base64') or ''))}")
        if not wake_check:
            await session.send_status("transcribing", "جاري فهم الصوت...", task_id=task_id)
        try:
            stt_res = await asyncio.to_thread(
                app.state.stt.transcribe_base64, str(msg.payload.get("audio_base64") or "")
            )
            _bdbg(f"STT done wake_check={wake_check} res={stt_res}")
        except Exception as exc:
            _bdbg(f"STT exc={exc}")
            if wake_check:
                await session.send_status("wake_miss", "", task_id=task_id)
                return
            await session.send(
                make_message(MessageType.ERROR, {"error": str(exc)}, task_id=task_id)
            )
            return

        if not stt_res.get("ok"):
            if wake_check:
                await session.send_status("wake_miss", "", task_id=task_id)
                return
            await session.send(
                make_message(
                    MessageType.ASSISTANT_RESPONSE,
                    {"text": stt_res.get("error", "لم أفهم الصوت.")},
                    task_id=task_id,
                )
            )
            return

        raw_spoken = str(stt_res["text"]).strip()
        if wake_check:
            matched, remaining_cmd = extract_wake_command(raw_spoken)
            if not matched:
                await session.send_status("wake_miss", raw_spoken, task_id=task_id)
                return
            await session.send_status("wake_triggered", raw_spoken, task_id=task_id)
            if not remaining_cmd:
                # Pure wake call ("يا زين") -> greet warmly and keep active mic ready!
                greeting = "أهلاً! عاوز تعمل إيه؟"
                await session.send(
                    make_message(
                        MessageType.ASSISTANT_RESPONSE,
                        {
                            "text": greeting,
                            "user_text": raw_spoken,
                            "enter_active_listen": True,
                        },
                        task_id=task_id,
                    )
                )
                if speak:
                    tts_res = await app.state.tts.synthesize_base64(greeting)
                    if tts_res.get("ok"):
                        tts_res["text"] = greeting
                        tts_res["enter_active_listen"] = True
                        await session.send(
                            make_message(MessageType.VOICE_RESPONSE, tts_res, task_id=task_id)
                        )
                    else:
                        await session.send(
                            make_message(
                                MessageType.VOICE_RESPONSE,
                                {
                                    "ok": False,
                                    "fallback_text": greeting,
                                    "enter_active_listen": True,
                                },
                                task_id=task_id,
                            )
                        )
                return
            user_text = remaining_cmd
            enter_active_listen = True
        else:
            # Strip optional leading wake word if user kept saying "يا زين ..." in active mode
            matched, remaining_cmd = extract_wake_command(raw_spoken)
            user_text = remaining_cmd if (matched and remaining_cmd) else raw_spoken

        source = "voice"
        await session.send_status("transcribed", user_text, task_id=task_id)
    else:
        user_text = str(msg.payload.get("text") or "").strip()
        source = "text"

    if not user_text:
        return

    if source == "voice":
        from magi_brain.orchestrator.fast_path import match_fast_path_plan

        fast_preview = match_fast_path_plan(user_text, identity=app.state.config.get("identity"))
        needs_slow_ack = fast_preview is None or (
            not fast_preview.direct_reply
            and (
                len(fast_preview.steps) > 1
                or any(s.tool_name in {"web_search", "play_media", "browser_open"} for s in fast_preview.steps)
            )
        )
        if needs_slow_ack:
            await session.send_status("executing", "حاضر، جاري التنفيذ...", task_id=task_id)
            if speak:
                ack_phrase = "حاضر، جاري التنفيذ."
                ack_tts = await app.state.tts.synthesize_base64(ack_phrase)
                if ack_tts.get("ok"):
                    ack_tts["text"] = ack_phrase
                    ack_tts["is_ack"] = True
                    ack_tts["enter_active_listen"] = False
                    await session.send(
                        make_message(MessageType.VOICE_RESPONSE, ack_tts, task_id=task_id)
                    )

    reply = await app.state.orchestrator.handle_command(
        task_id=task_id,
        user_text=user_text,
        source=source,
        abort_event=session.abort_event,
        on_status=lambda s, d: session.send_status(s, d, task_id=task_id),
        on_token=lambda t: session.send(
            make_message(MessageType.STREAM_TOKEN, {"token": t}, task_id=task_id)
        ),
        call_windows_tool=lambda name, args: session.call_windows_tool(
            name, args, task_id=task_id
        ),
        request_confirmation=lambda name, args, dec: session.request_confirmation(
            name, args, dec, task_id=task_id
        ),
        history=session.history,
        identity=dict(app.state.config.get("identity") or {}),
    )
    session.append_turn(user_text, reply)

    await session.send(
        make_message(
            MessageType.ASSISTANT_RESPONSE,
            {
                "text": reply,
                "user_text": user_text,
                "enter_active_listen": enter_active_listen,
            },
            task_id=task_id,
        )
    )

    if speak and reply:
        tts_res = await app.state.tts.synthesize_base64(reply)
        if tts_res.get("ok"):
            tts_res["text"] = reply
            tts_res["enter_active_listen"] = enter_active_listen
            await session.send(
                make_message(MessageType.VOICE_RESPONSE, tts_res, task_id=task_id)
            )
        else:
            await session.send(
                make_message(
                    MessageType.VOICE_RESPONSE,
                    {
                        "ok": False,
                        "fallback_text": reply,
                        "error": tts_res.get("error", ""),
                        "enter_active_listen": enter_active_listen,
                    },
                    task_id=task_id,
                )
            )


def main() -> None:
    import uvicorn

    cfg = load_config()
    bridge = cfg.get("bridge") or {}
    host = str(bridge.get("host", "127.0.0.1"))
    port = int(bridge.get("port", 8765))
    uvicorn.run(create_app(cfg), host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
