"""Floating 3D animated companion window with autonomous screen roaming & real lip-sync."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QObject, QPoint, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QCursor, QGuiApplication
from PySide6.QtWidgets import QApplication, QMenu, QVBoxLayout, QWidget


class _AvatarJSBridge(QObject):
    """QtWebChannel bridge receiving pointer, command, and HUD events from the 3D scene."""

    def __init__(self, owner: "MagiAvatarWindow") -> None:
        super().__init__(owner)
        self._owner = owner

    @Slot(int, int)
    def dragMove(self, dx: int, dy: int) -> None:
        self._owner.move(self._owner.pos() + QPoint(dx, dy))

    @Slot(bool)
    def setDragging(self, dragging: bool) -> None:
        self._owner._dragging = dragging
        if dragging:
            self._owner._set_walking_js(False, 0)

    @Slot(bool)
    def setInputFocused(self, focused: bool) -> None:
        self._owner._input_focused = focused
        if focused:
            self._owner._set_walking_js(False, 0)

    @Slot(str)
    def submitCommand(self, text: str) -> None:
        clean = (text or "").strip()
        if clean:
            self._owner.sig_send_command.emit(clean)

    @Slot()
    def toggleMic(self) -> None:
        self._owner.sig_toggle_voice.emit()

    @Slot()
    def toggleSpeak(self) -> None:
        self._owner.sig_toggle_speak.emit()

    @Slot()
    def toggleRoaming(self) -> None:
        self._owner.toggle_roaming()

    @Slot()
    def openOverlay(self) -> None:
        self._owner.sig_open_overlay.emit()

    @Slot()
    def openMicSettings(self) -> None:
        self._owner.sig_open_mic_settings.emit()

    @Slot(int, int)
    def showContextMenu(self, sx: int, sy: int) -> None:
        self._owner.show_context_menu(QPoint(sx, sy))


class MagiAvatarWindow(QWidget):
    """Transparent always-on-top 3D character that moves on screen and speaks replies."""

    sig_send_command = Signal(str)
    sig_toggle_voice = Signal()
    sig_toggle_speak = Signal()
    sig_open_overlay = Signal()
    sig_open_mic_settings = Signal()
    sig_toggle_hands_free = Signal()

    sig_ui_state = Signal(str, str, bool)
    sig_listen_mode = Signal(str)
    sig_speak_state = Signal(bool, str)
    sig_speak_level = Signal(float)
    sig_mic_level = Signal(float)
    sig_bubble = Signal(str, bool)

    def __init__(
        self,
        *,
        on_send_command: Callable[[str], None],
        on_toggle_voice: Callable[[], None],
        on_toggle_speak: Callable[[], None],
        on_open_overlay: Callable[[], None],
        on_open_dashboard: Callable[[], None],
        on_open_mic_settings: Callable[[], None],
        on_abort: Callable[[], None],
        on_toggle_hands_free: Callable[[], None] | None = None,
        roaming_enabled: bool = True,
        speak_enabled: bool = True,
        avatar_model: str = "zayn",
    ) -> None:
        super().__init__()
        self._on_open_dashboard = on_open_dashboard
        self._on_abort = on_abort

        self._roaming_enabled = roaming_enabled
        self._speak_enabled = speak_enabled
        self._avatar_model = avatar_model
        self._listen_mode = "wake"
        self._dragging = False
        self._input_focused = False
        self._busy = False
        self._speaking = False
        self._web_ready = False
        self._view: Any = None
        self._channel: Any = None
        self._bridge = _AvatarJSBridge(self)

        self._walk_target: QPoint | None = None
        self._rest_ticks = 45
        self._is_walking = False
        self._walk_dir_x = 0

        self.setWindowTitle("زين 3D · Zayn Companion")
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(360, 510)

        self.sig_send_command.connect(on_send_command)
        self.sig_toggle_voice.connect(on_toggle_voice)
        self.sig_toggle_speak.connect(on_toggle_speak)
        self.sig_open_overlay.connect(on_open_overlay)
        self.sig_open_mic_settings.connect(on_open_mic_settings)
        if on_toggle_hands_free:
            self.sig_toggle_hands_free.connect(on_toggle_hands_free)

        self.sig_ui_state.connect(self._apply_ui_state)
        self.sig_listen_mode.connect(self._apply_listen_mode)
        self.sig_speak_state.connect(self._apply_speak_state)
        self.sig_speak_level.connect(self._apply_speak_level)
        self.sig_mic_level.connect(self._apply_mic_level)
        self.sig_bubble.connect(self._apply_bubble)

        self._build_view()
        self._place_initial()

        self._roam_timer = QTimer(self)
        self._roam_timer.setInterval(33)
        self._roam_timer.timeout.connect(self._tick)
        if QApplication.platformName() != "offscreen":
            self._roam_timer.start()

    def closeEvent(self, event: Any) -> None:
        self._roam_timer.stop()
        super().closeEvent(event)

    def _build_view(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        if QApplication.platformName() == "offscreen":
            return

        from PySide6.QtWebChannel import QWebChannel
        from PySide6.QtWebEngineCore import QWebEngineSettings
        from PySide6.QtWebEngineWidgets import QWebEngineView

        view = QWebEngineView(self)
        view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        view.setStyleSheet("background: transparent;")
        view.page().setBackgroundColor(Qt.GlobalColor.transparent)
        view.settings().setAttribute(QWebEngineSettings.WebAttribute.WebGLEnabled, True)
        view.settings().setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True
        )

        self._channel = QWebChannel(view.page())
        self._channel.registerObject("pyBridge", self._bridge)
        view.page().setWebChannel(self._channel)

        html_path = Path(__file__).resolve().parent / "assets" / "avatar_scene.html"
        view.loadFinished.connect(self._on_loaded)
        view.load(QUrl.fromLocalFile(str(html_path)))

        layout.addWidget(view)
        self._view = view

    def _on_loaded(self, ok: bool) -> None:
        self._web_ready = bool(ok)
        if ok:
            self.sync_controls(self._speak_enabled, self._roaming_enabled)
            self._apply_listen_mode(self._listen_mode)
            if self._avatar_model != "zayn":
                self.switch_model(self._avatar_model)

    def _run_js(self, code: str) -> None:
        if self._view is not None and self._web_ready:
            self._view.page().runJavaScript(code)

    def _place_initial(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        x = geo.right() - self.width() - 32
        y = geo.bottom() - self.height() - 10
        self.move(x, y)

    def _tick(self) -> None:
        if not self.isVisible() or not self._web_ready:
            return

        cur = QCursor.pos()
        center = self.frameGeometry().center()
        nx = max(-1.0, min(1.0, (cur.x() - center.x()) / 540.0))
        ny = max(-1.0, min(1.0, (center.y() - cur.y()) / 440.0))
        self._run_js(f"window.magiSetLook && window.magiSetLook({nx:.2f}, {ny:.2f});")

        if (
            not self._roaming_enabled
            or self._dragging
            or self._input_focused
            or self._busy
            or self._speaking
        ):
            if self._is_walking:
                self._set_walking_js(False, 0)
            return

        screen = QGuiApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()

        if self._walk_target is None:
            self._rest_ticks -= 1
            if self._rest_ticks <= 0:
                min_x = geo.left() + 20
                max_x = max(min_x + 20, geo.right() - self.width() - 20)
                min_y = max(geo.top() + 60, geo.bottom() - self.height() - 140)
                max_y = max(min_y, geo.bottom() - self.height() - 8)
                tx = random.randint(min_x, max_x)
                ty = random.randint(min_y, max_y)
                self._walk_target = QPoint(tx, ty)
            return

        pos = self.pos()
        dx = self._walk_target.x() - pos.x()
        dy = self._walk_target.y() - pos.y()
        dist = (dx * dx + dy * dy) ** 0.5
        if dist < 4.0:
            self._walk_target = None
            self._rest_ticks = random.randint(90, 210)
            self._set_walking_js(False, 0)
            return

        speed = 2.4
        step_x = round((dx / dist) * speed)
        step_y = round((dy / dist) * speed)
        if step_x == 0 and abs(dx) >= 1:
            step_x = 1 if dx > 0 else -1
        self.move(pos.x() + step_x, pos.y() + step_y)
        dir_x = 1 if dx > 4 else (-1 if dx < -4 else 0)
        if not self._is_walking or dir_x != self._walk_dir_x:
            self._set_walking_js(True, dir_x)

    def _set_walking_js(self, walking: bool, dir_x: int) -> None:
        self._is_walking = walking
        self._walk_dir_x = dir_x
        self._run_js(
            f"window.magiSetWalking && window.magiSetWalking({str(walking).lower()}, {dir_x});"
        )

    def sync_controls(self, speak_enabled: bool, roaming_enabled: bool | None = None) -> None:
        self._speak_enabled = speak_enabled
        if roaming_enabled is not None:
            self._roaming_enabled = roaming_enabled
        self._run_js(
            f"window.magiSyncControls && window.magiSyncControls({str(self._speak_enabled).lower()}, {str(self._roaming_enabled).lower()});"
        )

    def switch_model(self, model_type: str) -> None:
        self._avatar_model = model_type
        self._run_js(
            f"window.magiSwitchModel && window.magiSwitchModel({json.dumps(model_type)});"
        )

    def toggle_roaming(self) -> bool:
        self._roaming_enabled = not self._roaming_enabled
        if not self._roaming_enabled:
            self._walk_target = None
            self._set_walking_js(False, 0)
        self.sync_controls(self._speak_enabled, self._roaming_enabled)
        self._apply_bubble(
            "الحركة على الشاشة مفعّلة 🚶" if self._roaming_enabled else "تم إيقاف الحركة في المكان الحالي",
            False,
        )
        return self._roaming_enabled

    def toggle_visibility(self) -> None:
        if self.isVisible():
            self.hide()
        else:
            self.show()
            self.raise_()

    def show_context_menu(self, global_pos: QPoint) -> None:
        menu = QMenu(self)
        act_voice = QAction("🎤 تحدّث الآن (أو قُل يا زين)", menu)
        act_voice.triggered.connect(lambda: self.sig_toggle_voice.emit())

        act_hf = QAction("🎙 تفعيل / إيقاف النداء التلقائي (يا زين)", menu)
        act_hf.triggered.connect(lambda: self.sig_toggle_hands_free.emit())

        act_overlay = QAction("💬 نافذة المحادثة الكاملة (Ctrl+Alt+M)", menu)
        act_overlay.triggered.connect(lambda: self.sig_open_overlay.emit())

        act_roam = QAction(
            "⏸ إيقاف الحركة على الشاشة" if self._roaming_enabled else "🚶 تفعيل الحركة على الشاشة",
            menu,
        )
        act_roam.triggered.connect(self.toggle_roaming)

        act_model = QAction(
            "🤖 التبديل إلى مظهر الروبوت التعبيري"
            if self._avatar_model == "zayn"
            else "👤 التبديل إلى شخصية زين 3D",
            menu,
        )
        act_model.triggered.connect(
            lambda: self.switch_model("robot" if self._avatar_model == "zayn" else "zayn")
        )

        act_speak = QAction(
            "🔇 كتم صوت زين" if self._speak_enabled else "🔊 تفعيل صوت زين",
            menu,
        )
        act_speak.triggered.connect(lambda: self.sig_toggle_speak.emit())

        act_mic_perm = QAction("🔓 إعدادات صلاحية المايكروفون", menu)
        act_mic_perm.triggered.connect(lambda: self.sig_open_mic_settings.emit())

        act_dash = QAction("⚙ مركز التحكم والإعدادات", menu)
        act_dash.triggered.connect(self._on_open_dashboard)

        act_abort = QAction("■ إيقاف المهمة الحالية", menu)
        act_abort.triggered.connect(self._on_abort)

        act_hide = QAction("✕ إخفاء الشخصية 3D", menu)
        act_hide.triggered.connect(self.hide)

        menu.addAction(act_voice)
        menu.addAction(act_hf)
        menu.addAction(act_overlay)
        menu.addSeparator()
        menu.addAction(act_roam)
        menu.addAction(act_model)
        menu.addAction(act_speak)
        menu.addAction(act_mic_perm)
        menu.addAction(act_dash)
        menu.addSeparator()
        menu.addAction(act_abort)
        menu.addAction(act_hide)
        menu.exec(global_pos)

    def _apply_ui_state(self, mode: str, detail: str, show_perm: bool) -> None:
        self._busy = mode in {"listening", "thinking", "executing", "transcribing", "running"}
        if self._busy:
            self._set_walking_js(False, 0)
        self._run_js(
            f"window.magiSetState && window.magiSetState({json.dumps(mode)}, {json.dumps(detail, ensure_ascii=False)}, {str(show_perm).lower()});"
        )

    def _apply_listen_mode(self, mode: str) -> None:
        self._listen_mode = mode
        self._run_js(f"window.magiSetListenMode && window.magiSetListenMode({json.dumps(mode)});")

    def _apply_speak_state(self, speaking: bool, text: str) -> None:
        self._speaking = speaking
        if speaking:
            self._set_walking_js(False, 0)
        self._run_js(
            f"window.magiSetSpeakState && window.magiSetSpeakState({str(speaking).lower()}, {json.dumps(text, ensure_ascii=False)});"
        )

    def _apply_speak_level(self, level: float) -> None:
        self._run_js(f"window.magiSetSpeakLevel && window.magiSetSpeakLevel({level:.3f});")

    def _apply_mic_level(self, level: float) -> None:
        self._run_js(f"window.magiSetMicLevel && window.magiSetMicLevel({level:.3f});")

    def _apply_bubble(self, text: str, show_perm: bool) -> None:
        self._run_js(
            f"window.magiShowBubble && window.magiShowBubble({json.dumps(text, ensure_ascii=False)}, {str(show_perm).lower()}, 7500);"
        )
