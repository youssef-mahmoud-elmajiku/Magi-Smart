"""End-to-end WebSocket bridge test (Ubuntu Brain <-> Windows Executor) & UI smoke tests."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from magi_shared.protocol import MessageType, make_message, parse_message
from magi_shared.safety import SafetyPolicy
from magi_brain.main import create_app
from magi_win.executor.dispatcher import WindowsExecutor
from magi_win.security.gate import SafetyGate
from magi_win.security.kill_switch import KillSwitch


def test_e2e_websocket_auth_fast_path_and_confirm(tmp_path: Path) -> None:
    cfg: dict[str, Any] = {
        "llm": {"mode": "local", "ollama_url": "http://127.0.0.1:11434", "text_model": "qwen2.5:3b"},
        "voice": {"speak_responses": False},
        "safety": {"confirm_medium": False, "confirm_critical": True},
        "memory": {"db_path": str(tmp_path / "e2e.db")},
    }
    app = create_app(config=cfg, token="secret-test-token")
    executor = WindowsExecutor(SafetyGate(SafetyPolicy(), KillSwitch()))
    client = TestClient(app)

    # Reject bad token
    with client.websocket_connect("/ws") as ws_bad:
        ws_bad.send_text(make_message(MessageType.AUTH, {"token": "wrong"}).to_json())
        reply = parse_message(ws_bad.receive_text())
        assert reply.type == MessageType.AUTH_ERROR.value

    target_file = tmp_path / "e2e_created.txt"
    with client.websocket_connect("/ws") as ws:
        ws.send_text(
            make_message(MessageType.AUTH, {"token": "secret-test-token"}).to_json()
        )
        auth_ok = parse_message(ws.receive_text())
        assert auth_ok.type == MessageType.AUTH_OK.value

        # Send Fast-Path Arabic command to create a file on Windows
        ws.send_text(
            make_message(
                MessageType.USER_COMMAND,
                {"text": f"create file {target_file}", "speak": False},
            ).to_json()
        )

        final_reply = ""
        while True:
            msg = parse_message(ws.receive_text())
            if msg.type == MessageType.TOOL_CALL.value:
                import asyncio

                res = asyncio.run(
                    executor.execute(
                        msg.payload["tool_name"],
                        msg.payload["arguments"],
                        already_confirmed=False,
                    )
                )
                ws.send_text(
                    make_message(
                        MessageType.TOOL_RESULT,
                        {"call_id": msg.id, "result": res},
                        task_id=msg.task_id,
                    ).to_json()
                )
            elif msg.type == MessageType.ASSISTANT_RESPONSE.value:
                final_reply = msg.payload["text"]
                break

        assert target_file.exists()
        assert "تم إنشاء الملف" in final_reply


def test_e2e_wake_word_voice_flow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg: dict[str, Any] = {
        "llm": {"mode": "local", "ollama_url": "http://127.0.0.1:11434", "text_model": "qwen2.5:3b"},
        "voice": {"speak_responses": False},
        "memory": {"db_path": str(tmp_path / "wake.db")},
    }
    app = create_app(config=cfg, token="wake-tok")
    transcripts = iter(["كلام عادي في الغرفة", "يا زين", "يا زين حالة الجهاز"])
    monkeypatch.setattr(
        app.state.stt,
        "transcribe_base64",
        lambda _b64: {"ok": True, "text": next(transcripts), "language": "ar"},
    )
    client = TestClient(app)
    with client.websocket_connect("/ws") as ws:
        ws.send_text(make_message(MessageType.AUTH, {"token": "wake-tok"}).to_json())
        assert parse_message(ws.receive_text()).type == MessageType.AUTH_OK.value

        # 1. Non-wake chatter -> silent wake_miss
        ws.send_text(
            make_message(
                MessageType.VOICE_AUDIO,
                {"audio_base64": "AAAA", "wake_check": True, "speak": False},
            ).to_json()
        )
        miss = parse_message(ws.receive_text())
        assert miss.type == MessageType.STATUS_UPDATE.value
        assert miss.payload["state"] == "wake_miss"

        # 2. Pure wake call ("يا زين") -> friendly prompt + enter_active_listen=True
        ws.send_text(
            make_message(
                MessageType.VOICE_AUDIO,
                {"audio_base64": "AAAA", "wake_check": True, "speak": False},
            ).to_json()
        )
        trig = parse_message(ws.receive_text())
        assert trig.payload["state"] == "wake_triggered"
        resp = parse_message(ws.receive_text())
        assert resp.type == MessageType.ASSISTANT_RESPONSE.value
        assert "عاوز تعمل إيه" in resp.payload["text"]
        assert resp.payload["enter_active_listen"] is True


def test_pyside6_ui_smoke(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from magi_win.ui.dashboard import MagiDashboardWindow
    from magi_win.ui.overlay import MagiOverlayWindow
    from magi_win.ui.tray import WinHotkeyFilter, create_magi_icon

    app = QApplication.instance() or QApplication([])
    icon = create_magi_icon("#22C55E")
    assert not icon.isNull()
    hk = WinHotkeyFilter(on_overlay_hotkey=lambda: None, on_voice_hotkey=lambda: None)
    assert hk is not None
    overlay = MagiOverlayWindow(
        on_send_command=lambda _t, _s: None,
        on_toggle_voice=lambda: False,
        on_confirm_reply=lambda _c, _a: None,
        on_abort=lambda: None,
        on_open_dashboard=lambda: None,
    )
    overlay.show()
    assert overlay.confirm_card.isVisible() is False
    overlay.sig_connection.emit(True, "Connected")
    overlay.sig_confirm_request.emit(
        "c1", {"tool_name": "delete_path", "risk": "critical", "reason": "test", "arguments": {}}
    )
    app.processEvents()
    assert overlay.confirm_card.isVisible() is True

    dash = MagiDashboardWindow(
        fetch_json=lambda _p: {"audit": [], "macros": [], "config": {}},
        post_json=lambda _p, _b: {"ok": True},
        on_run_macro=lambda _m: None,
    )
    assert dash.tabs.count() == 3

    from magi_win.ui.avatar_3d import MagiAvatarWindow
    from magi_win.audio.audio_io import check_microphone_permission

    mic_diag = check_microphone_permission()
    assert "ok" in mic_diag and "permission_allowed" in mic_diag

    avatar = MagiAvatarWindow(
        on_send_command=lambda _t: None,
        on_toggle_voice=lambda: None,
        on_toggle_speak=lambda: None,
        on_open_overlay=lambda: None,
        on_open_dashboard=lambda: None,
        on_open_mic_settings=lambda: None,
        on_abort=lambda: None,
    )
    assert avatar.toggle_roaming() is False
    assert avatar.toggle_roaming() is True
    avatar.close()
    overlay.close()
    dash.close()
    app.processEvents()
