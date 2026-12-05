"""System Tray icon and native Windows RegisterHotKey global shortcut handler."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from typing import Any, Callable

from PySide6.QtCore import QAbstractNativeEventFilter, Qt
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

_WM_HOTKEY = 0x0312
_MOD_ALT = 0x0001
_MOD_CONTROL = 0x0002
_MOD_NOREPEAT = 0x4000
_VK_SPACE = 0x20
_VK_M = 0x4D
_VK_V = 0x56

_HOTKEY_OVERLAY_ID = 101
_HOTKEY_OVERLAY_ALT_ID = 103
_HOTKEY_VOICE_ID = 102


class WinHotkeyFilter(QAbstractNativeEventFilter):
    """Captures WM_HOTKEY events from Windows without third-party keyboard hooks."""

    def __init__(
        self,
        *,
        on_overlay_hotkey: Callable[[], None],
        on_voice_hotkey: Callable[[], None],
    ) -> None:
        super().__init__()
        self._on_overlay = on_overlay_hotkey
        self._on_voice = on_voice_hotkey

    def register(self) -> None:
        if sys.platform != "win32":
            return
        user32 = ctypes.windll.user32
        # Ctrl+Alt+M is reliable on Windows 11 (Alt+Space is often claimed by Windows/PowerToys)
        user32.RegisterHotKey(
            None, _HOTKEY_OVERLAY_ID, _MOD_CONTROL | _MOD_ALT | _MOD_NOREPEAT, _VK_M
        )
        user32.RegisterHotKey(
            None, _HOTKEY_OVERLAY_ALT_ID, _MOD_ALT | _MOD_NOREPEAT, _VK_SPACE
        )
        user32.RegisterHotKey(
            None, _HOTKEY_VOICE_ID, _MOD_CONTROL | _MOD_ALT | _MOD_NOREPEAT, _VK_V
        )

    def unregister(self) -> None:
        if sys.platform != "win32":
            return
        user32 = ctypes.windll.user32
        user32.UnregisterHotKey(None, _HOTKEY_OVERLAY_ID)
        user32.UnregisterHotKey(None, _HOTKEY_OVERLAY_ALT_ID)
        user32.UnregisterHotKey(None, _HOTKEY_VOICE_ID)

    def nativeEventFilter(self, eventType: Any, message: Any) -> tuple[bool, int]:
        if sys.platform != "win32":
            return False, 0
        try:
            msg_ptr = ctypes.cast(int(message), ctypes.POINTER(wintypes.MSG))
            if msg_ptr.contents.message == _WM_HOTKEY:
                hk_id = int(msg_ptr.contents.wParam)
                if hk_id in (_HOTKEY_OVERLAY_ID, _HOTKEY_OVERLAY_ALT_ID):
                    self._on_overlay()
                    return True, 0
                if hk_id == _HOTKEY_VOICE_ID:
                    self._on_voice()
                    return True, 0
        except Exception:
            pass
        return False, 0


def create_magi_icon(color_hex: str = "#38BDF8") -> QIcon:
    """Render a crisp programmatic Magi orb icon for the Windows System Tray."""
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#0F172A"))
    painter.setPen(QColor(color_hex))
    painter.drawEllipse(4, 4, 56, 56)
    painter.setPen(QColor("#F8FAFC"))
    painter.setFont(QFont("Segoe UI", 26, QFont.Weight.Bold))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "Z")
    painter.end()
    return QIcon(pixmap)


class MagiTrayManager:
    """Manages the Windows System Tray icon, quick actions, and global hotkeys."""

    def __init__(
        self,
        *,
        app: QApplication,
        on_toggle_overlay: Callable[[], None],
        on_voice_hotkey: Callable[[], None],
        on_open_dashboard: Callable[[], None],
        on_abort: Callable[[], None],
        on_quit: Callable[[], None],
        on_toggle_avatar: Callable[[], None] | None = None,
        on_open_mic_settings: Callable[[], None] | None = None,
    ) -> None:
        self.tray = QSystemTrayIcon(create_magi_icon("#F59E0B"), parent=app)
        self.tray.setToolTip("زين المساعد الذكي · Zayn AI (Ctrl+Alt+M)")

        menu = QMenu()
        if on_toggle_avatar:
            act_avatar = QAction("🎭 إظهار / إخفاء الشخصية 3D", menu)
            act_avatar.triggered.connect(on_toggle_avatar)
            menu.addAction(act_avatar)

        act_show = QAction("💬 نافذة المحادثة (Ctrl+Alt+M)", menu)
        act_show.triggered.connect(on_toggle_overlay)
        act_voice = QAction("🎤 أمر صوتي (Ctrl+Alt+V)", menu)
        act_voice.triggered.connect(on_voice_hotkey)
        act_dash = QAction("⚙ مركز التحكم والإعدادات", menu)
        act_dash.triggered.connect(on_open_dashboard)
        act_abort = QAction("■ إيقاف المهمة الحالية (طوارئ)", menu)
        act_abort.triggered.connect(on_abort)
        act_quit = QAction("✕ خروج", menu)
        act_quit.triggered.connect(on_quit)

        menu.addAction(act_show)
        menu.addAction(act_voice)
        if on_open_mic_settings:
            act_mic = QAction("🔓 إعدادات صلاحية المايكروفون", menu)
            act_mic.triggered.connect(on_open_mic_settings)
            menu.addAction(act_mic)
        menu.addAction(act_dash)
        menu.addSeparator()
        menu.addAction(act_abort)
        menu.addSeparator()
        menu.addAction(act_quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: on_toggle_overlay()
            if reason == QSystemTrayIcon.ActivationReason.Trigger
            else None
        )
        self.tray.show()

        self.hotkey_filter = WinHotkeyFilter(
            on_overlay_hotkey=on_toggle_overlay,
            on_voice_hotkey=on_voice_hotkey,
        )
        app.installNativeEventFilter(self.hotkey_filter)
        self.hotkey_filter.register()

    def set_connected(self, connected: bool) -> None:
        self.tray.setIcon(create_magi_icon("#22C55E" if connected else "#EF4444"))

    def cleanup(self) -> None:
        self.hotkey_filter.unregister()
        self.tray.hide()
