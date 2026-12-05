"""Main entrypoint for Magi on Windows 11 (launches WSL2 Brain, 3D Companion, Tray, and Overlay UI)."""

from __future__ import annotations

import os
import sys
import time
import traceback

from PySide6.QtCore import QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from magi_shared.safety import SafetyPolicy
from magi_win.audio.audio_io import AudioIO, open_mic_privacy_settings
from magi_win.bridge.ws_client import BrainBridgeClient
from magi_win.bridge.wsl_lifecycle import start_wsl_brain
from magi_win.config import app_data_dir, get_or_create_bridge_token, load_config
from magi_win.executor.dispatcher import WindowsExecutor
from magi_win.security.gate import SafetyGate
from magi_win.security.kill_switch import KillSwitch
from magi_win.ui.avatar_3d import MagiAvatarWindow
from magi_win.ui.dashboard import MagiDashboardWindow
from magi_win.ui.overlay import MagiOverlayWindow
from magi_win.ui.tray import MagiTrayManager

_SINGLE_INSTANCE_SERVER = "MagiDesktopCompanionV2"


def _send_to_running_instance(cmd: bytes) -> bool:
    sock = QLocalSocket()
    sock.connectToServer(_SINGLE_INSTANCE_SERVER)
    if not sock.waitForConnected(350):
        return False
    sock.write(cmd)
    sock.flush()
    sock.waitForBytesWritten(350)
    acked = sock.waitForReadyRead(600)
    sock.disconnectFromServer()
    return acked


def _run_app() -> int:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    replace_existing = "--replace" in sys.argv
    local_server: QLocalServer | None = None
    if app.platformName() != "offscreen" and not os.environ.get("MAGI_MULTI_INSTANCE"):
        if replace_existing:
            if _send_to_running_instance(b"QUIT"):
                time.sleep(0.55)
        elif _send_to_running_instance(b"SHOW"):
            return 0
        QLocalServer.removeServer(_SINGLE_INSTANCE_SERVER)
        local_server = QLocalServer(app)
        local_server.listen(_SINGLE_INSTANCE_SERVER)

    cfg = load_config()
    token = get_or_create_bridge_token()
    bridge_cfg = cfg.get("bridge") or {}
    safety_cfg = cfg.get("safety") or {}
    voice_cfg = cfg.get("voice") or {}
    ui_cfg = cfg.get("ui") or {}

    if bool(bridge_cfg.get("auto_start_wsl", True)):
        start_wsl_brain(cfg, token, replace=replace_existing)

    kill_switch = KillSwitch()
    if bool((cfg.get("app") or {}).get("emergency_kill_enabled", True)):
        kill_switch.start_monitoring()

    policy = SafetyPolicy(
        confirm_medium=bool(safety_cfg.get("confirm_medium", False)),
        confirm_critical=bool(safety_cfg.get("confirm_critical", True)),
        recycle_bin_by_default=bool(safety_cfg.get("recycle_bin_by_default", True)),
    )
    executor = WindowsExecutor(
        SafetyGate(policy=policy, kill_switch=kill_switch)
    )

    speak_state = {"enabled": bool(voice_cfg.get("speak_responses", True))}
    hands_free_cfg = bool(voice_cfg.get("hands_free", True))
    pending_meta: dict[str, bool] = {"enter_active_listen": False}

    bridge: BrainBridgeClient | None = None
    overlay: MagiOverlayWindow | None = None
    avatar: MagiAvatarWindow | None = None
    dashboard: MagiDashboardWindow | None = None
    tray: MagiTrayManager | None = None
    audio_io: AudioIO | None = None

    def _vdbg(msg: str) -> None:
        try:
            log_p = app_data_dir() / "voice_debug.log"
            with log_p.open("a", encoding="utf-8") as fh:
                fh.write(f"[{time.strftime('%H:%M:%S')}] {msg}\n")
        except Exception:
            pass

    def on_hands_free_utterance(audio_b64: str, wake_check: bool) -> None:
        if not bridge or not audio_b64:
            return
        sent = bridge.send_voice_audio(
            audio_b64,
            speak=speak_state["enabled"],
            wake_check=wake_check,
        )
        _vdbg(f"utterance sent={sent} wake_check={wake_check} bytes_b64={len(audio_b64)}")
        if not sent:
            return
        if audio_io:
            audio_io.set_busy(True)
        if avatar and not wake_check:
            avatar.sig_ui_state.emit("thinking", "جاري فهم طلبك...", False)

    audio_io = AudioIO(
        on_speak_state=lambda speaking, text: (
            avatar.sig_speak_state.emit(speaking, text) if avatar else None
        ),
        on_speak_level=lambda lvl: (
            avatar.sig_speak_level.emit(lvl) if avatar else None
        ),
        on_input_level=lambda lvl: (
            avatar.sig_mic_level.emit(lvl) if avatar else None
        ),
        on_hands_free_utterance=on_hands_free_utterance,
        on_listen_mode=lambda mode: (
            avatar.sig_listen_mode.emit(mode) if avatar else None
        ),
    )

    def send_command(text: str, speak: bool) -> None:
        kill_switch.reset()
        audio_io.set_busy(True)
        if avatar:
            avatar.sig_ui_state.emit("thinking", "جاري التنفيذ...", False)
        if bridge:
            bridge.send_command(text, speak=speak)

    def send_from_avatar(text: str) -> None:
        if overlay:
            overlay.add_user_message(text)
        send_command(text, speak_state["enabled"])

    def toggle_voice() -> bool:
        kill_switch.reset()
        if audio_io.hands_free_enabled:
            if audio_io.is_in_active_dialog():
                audio_io.deactivate_dialog_window()
                if overlay:
                    overlay.sig_mic_state.emit(False)
                return False
            audio_io.activate_dialog_window(14.0)
            if avatar:
                avatar.sig_ui_state.emit("listening", "أسمعك الآن... تكلّم", False)
            if overlay:
                overlay.sig_mic_state.emit(True)
            return True

        if not audio_io.is_recording:
            ok = audio_io.start_recording()
            if not ok:
                err = audio_io.last_error or "تعذّر فتح المايكروفون."
                if overlay:
                    overlay.sig_mic_error.emit(err)
                if avatar:
                    avatar.sig_ui_state.emit("idle", "", False)
                    avatar.sig_bubble.emit(err, True)
                return False
            if avatar:
                avatar.sig_ui_state.emit("listening", "جاري الاستماع...", False)
            if overlay:
                overlay.sig_mic_state.emit(True)
            return True

        audio_b64 = audio_io.stop_recording_base64()
        if overlay:
            overlay.sig_mic_state.emit(False)
        if not audio_b64:
            err = audio_io.last_error or "لم يتم التقاط صوت واضح."
            if avatar:
                avatar.sig_ui_state.emit("idle", "", False)
                avatar.sig_bubble.emit(err, False)
            if overlay:
                overlay.sig_mic_error.emit(err)
            return False

        audio_io.set_busy(True)
        if avatar:
            avatar.sig_ui_state.emit("thinking", "جاري فهم الصوت...", False)
        if bridge:
            bridge.send_voice_audio(audio_b64, speak=speak_state["enabled"], wake_check=False)
        return False

    def toggle_hands_free() -> None:
        if audio_io.hands_free_enabled:
            audio_io.stop_hands_free()
            if avatar:
                avatar.sig_bubble.emit("تم إيقاف النداء التلقائي (اضغط 🎤 للتحدث).", False)
        else:
            ok = audio_io.start_hands_free()
            if ok:
                if avatar:
                    avatar.sig_bubble.emit('تم تفعيل النداء التلقائي! قُل "يا زين" في أي وقت.', False)
            else:
                err = audio_io.last_error or "تعذّر فتح المايكروفون."
                if avatar:
                    avatar.sig_bubble.emit(err, True)
                if overlay:
                    overlay.sig_mic_error.emit(err)

    def set_speak_enabled(enabled: bool) -> None:
        speak_state["enabled"] = enabled
        if overlay:
            overlay.set_speak_enabled(enabled)
        if avatar:
            avatar.sync_controls(enabled)

    def toggle_speak_from_avatar() -> None:
        new_val = not speak_state["enabled"]
        set_speak_enabled(new_val)
        if avatar:
            avatar.sig_bubble.emit(
                "تم تفعيل صوت زين 🔊" if new_val else "تم كتم صوت زين 🔇", False
            )

    def confirm_reply(call_id: str, approved: bool) -> None:
        if bridge:
            bridge.send_confirm_response(call_id, approved)

    def abort_all() -> None:
        audio_io.set_busy(False)
        audio_io.deactivate_dialog_window()
        if bridge:
            bridge.send_abort()
        if avatar:
            avatar.sig_ui_state.emit("idle", "تم الإيقاف", False)

    def open_dashboard() -> None:
        if dashboard:
            dashboard.show_and_refresh()

    def _after_speech_done(enter_active: bool) -> None:
        audio_io.set_busy(False)
        if enter_active and audio_io.hands_free_enabled:
            audio_io.activate_dialog_window(14.0)

    def handle_voice_response(payload: dict[str, object]) -> None:
        is_ack = bool(payload.get("is_ack", False))
        if is_ack:
            if payload.get("ok"):
                audio_io.play_base64(
                    str(payload.get("audio_base64") or ""),
                    str(payload.get("format") or "wav"),
                    str(payload.get("text") or ""),
                )
            return

        enter_active = bool(
            payload.get("enter_active_listen", pending_meta.get("enter_active_listen", False))
        )
        pending_meta["enter_active_listen"] = False
        if payload.get("ok"):
            audio_io.play_base64(
                str(payload.get("audio_base64") or ""),
                str(payload.get("format") or "wav"),
                str(payload.get("text") or ""),
                on_done=lambda: _after_speech_done(enter_active),
            )
        elif payload.get("fallback_text") and speak_state["enabled"]:
            audio_io.speak_local_fallback(
                str(payload.get("fallback_text") or ""),
                on_done=lambda: _after_speech_done(enter_active),
            )
        else:
            _after_speech_done(enter_active)

    def handle_status(state: str, detail: str) -> None:
        if state == "wake_miss":
            _vdbg(f"wake_miss: {detail!r}")
            audio_io.set_busy(False)
            return
        if state == "wake_triggered":
            _vdbg(f"wake_triggered: {detail!r}")
            if avatar:
                avatar.sig_ui_state.emit("wake_triggered", "أهلاً!", False)
            return
        if overlay:
            overlay.sig_status.emit(state, detail)
        if avatar:
            mode = state if state in {"thinking", "executing", "transcribing", "running"} else "idle"
            avatar.sig_ui_state.emit(mode, detail, False)

    def handle_response_meta(payload: dict[str, Any]) -> None:
        pending_meta["enter_active_listen"] = bool(payload.get("enter_active_listen", False))

    def handle_response(resp: str, usr: str) -> None:
        _vdbg(f"assistant_response usr={usr!r} resp={resp[:80]!r}")
        if overlay:
            overlay.sig_response.emit(resp, usr)
            overlay.sig_mic_state.emit(False)
        if avatar:
            avatar.sig_ui_state.emit("happy", "", False)
            if resp:
                avatar.sig_bubble.emit(resp, False)
        if not speak_state["enabled"]:
            _after_speech_done(pending_meta.get("enter_active_listen", False))

    def open_mic_settings() -> None:
        open_mic_privacy_settings()

    def quit_app() -> None:
        audio_io.stop_hands_free()
        kill_switch.stop_monitoring()
        if tray:
            tray.cleanup()
        if bridge:
            bridge.stop()
        app.quit()

    avatar = MagiAvatarWindow(
        on_send_command=send_from_avatar,
        on_toggle_voice=lambda: toggle_voice(),
        on_toggle_speak=toggle_speak_from_avatar,
        on_open_overlay=lambda: overlay.toggle_visibility() if overlay else None,
        on_open_dashboard=open_dashboard,
        on_open_mic_settings=open_mic_settings,
        on_abort=abort_all,
        on_toggle_hands_free=toggle_hands_free,
        roaming_enabled=bool(ui_cfg.get("avatar_roaming", True)),
        speak_enabled=speak_state["enabled"],
        avatar_model=str(ui_cfg.get("avatar_model", "zayn")),
    )

    overlay = MagiOverlayWindow(
        on_send_command=send_command,
        on_toggle_voice=toggle_voice,
        on_confirm_reply=confirm_reply,
        on_abort=abort_all,
        on_open_dashboard=open_dashboard,
        on_toggle_avatar=avatar.toggle_visibility,
        on_open_mic_settings=open_mic_settings,
        on_speak_changed=set_speak_enabled,
        speak_enabled=speak_state["enabled"],
    )

    bridge = BrainBridgeClient(
        host=str(bridge_cfg.get("host", "127.0.0.1")),
        port=int(bridge_cfg.get("port", 8765)),
        token=token,
        executor=executor,
        on_connected=lambda ok, msg: (
            overlay.sig_connection.emit(ok, msg),
            avatar.sig_ui_state.emit("idle", "" if ok else msg, False),
            tray.set_connected(ok) if tray else None,
        ),
        on_status=handle_status,
        on_token=lambda tok: overlay.sig_token.emit(tok),
        on_response=handle_response,
        on_response_meta=handle_response_meta,
        on_voice_response=handle_voice_response,
        on_confirm_request=lambda cid, payload: overlay.sig_confirm_request.emit(cid, payload),
    )

    dashboard = MagiDashboardWindow(
        fetch_json=bridge.fetch_http_json,
        post_json=bridge.post_http_json,
        on_run_macro=lambda name: send_command(name, speak_state["enabled"]),
    )

    tray = MagiTrayManager(
        app=app,
        on_toggle_overlay=overlay.toggle_visibility,
        on_voice_hotkey=lambda: toggle_voice(),
        on_open_dashboard=open_dashboard,
        on_abort=abort_all,
        on_quit=quit_app,
        on_toggle_avatar=avatar.toggle_visibility,
        on_open_mic_settings=open_mic_settings,
    )

    if local_server is not None:
        def _on_second_instance() -> None:
            sock = local_server.nextPendingConnection()
            cmd = b""
            if sock:
                sock.waitForReadyRead(200)
                cmd = bytes(sock.readAll()).strip()
                sock.write(b"ACK")
                sock.flush()
                sock.waitForBytesWritten(200)
                sock.close()
            if cmd == b"QUIT":
                quit_app()
                return
            avatar.show()
            avatar.raise_()
            overlay.show()
            overlay.raise_()
            overlay.activateWindow()

        local_server.newConnection.connect(_on_second_instance)

    bridge.start()
    if app.platformName() != "offscreen" and hands_free_cfg:
        hf_ok = audio_io.start_hands_free()
        _vdbg(f"start_hands_free ok={hf_ok} err={audio_io.last_error!r}")
        if not hf_ok:
            err = audio_io.last_error or "تعذّر تفعيل الاستماع التلقائي للمايكروفون."
            QTimer.singleShot(1400, lambda: avatar.sig_bubble.emit(err, True))
            QTimer.singleShot(1400, lambda: overlay.sig_mic_error.emit(err))

    if bool(ui_cfg.get("show_avatar_3d", True)):
        avatar.show()
        QTimer.singleShot(
            1500,
            lambda: avatar.sig_bubble.emit(
                'أهلاً! أنا زين، قُل "يا زين" في أي وقت وسأرد عليك فوراً.', False
            ),
        )
    if bool(ui_cfg.get("show_overlay_on_startup", False)):
        overlay.show()
    return app.exec()


def main() -> int:
    try:
        return _run_app()
    except Exception:
        log_path = app_data_dir() / "win_crash.log"
        log_path.write_text(traceback.format_exc(), encoding="utf-8")
        raise


if __name__ == "__main__":
    raise SystemExit(main())
