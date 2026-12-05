"""Floating Spotlight command bar, live chat stream, and safety confirmation overlay."""

from __future__ import annotations

import json
from typing import Any, Callable

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from magi_win.ui.theme import MAGI_STYLESHEET


class MagiOverlayWindow(QWidget):
    """Frameless always-on-top floating command bar and live chat window."""

    sig_connection = Signal(bool, str)
    sig_status = Signal(str, str)
    sig_token = Signal(str)
    sig_response = Signal(str, str)
    sig_confirm_request = Signal(str, dict)
    sig_mic_state = Signal(bool)
    sig_mic_error = Signal(str)

    def __init__(
        self,
        *,
        on_send_command: Callable[[str, bool], None],
        on_toggle_voice: Callable[[], bool],
        on_confirm_reply: Callable[[str, bool], None],
        on_abort: Callable[[], None],
        on_open_dashboard: Callable[[], None],
        on_toggle_avatar: Callable[[], None] | None = None,
        on_open_mic_settings: Callable[[], None] | None = None,
        on_speak_changed: Callable[[bool], None] | None = None,
        speak_enabled: bool = True,
    ) -> None:
        super().__init__()
        self._on_send_command = on_send_command
        self._on_toggle_voice = on_toggle_voice
        self._on_confirm_reply = on_confirm_reply
        self._on_abort = on_abort
        self._on_open_dashboard = on_open_dashboard
        self._on_toggle_avatar = on_toggle_avatar
        self._on_open_mic_settings = on_open_mic_settings
        self._on_speak_changed = on_speak_changed

        self._drag_offset: QPoint | None = None
        self._pending_confirm_id: str | None = None
        self._speak_enabled = speak_enabled
        self._streaming_active = False

        self.setWindowTitle("زين · Zayn")
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMinimumWidth(680)
        self.resize(740, 440)

        self._build_ui()
        self._connect_signals()
        self._center_top()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)

        root = QWidget(self)
        root.setObjectName("MagiRoot")
        root.setStyleSheet(MAGI_STYLESHEET)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 12, 16, 14)
        layout.setSpacing(10)

        # Header Bar
        header = QHBoxLayout()
        self.dot_label = QLabel("●")
        self.dot_label.setStyleSheet("color: #F59E0B; font-size: 14px;")
        self.title_label = QLabel("زين · Zayn")
        self.title_label.setObjectName("TitleLabel")
        self.status_badge = QLabel("جاري الاتصال بـ Ubuntu...")
        self.status_badge.setObjectName("StatusBadge")

        self.speak_btn = QPushButton("🔊 نطق مفعّل" if self._speak_enabled else "🔇 صامت")
        self.speak_btn.setCheckable(True)
        self.speak_btn.setChecked(self._speak_enabled)
        self.speak_btn.clicked.connect(self._toggle_speak)

        self.avatar_btn = QPushButton("🎭 3D")
        self.avatar_btn.clicked.connect(
            lambda: self._on_toggle_avatar() if self._on_toggle_avatar else None
        )

        self.dash_btn = QPushButton("⚙ لوحة التحكم")
        self.dash_btn.clicked.connect(self._on_open_dashboard)

        self.abort_btn = QPushButton("■ إيقاف")
        self.abort_btn.setObjectName("DangerBtn")
        self.abort_btn.clicked.connect(self._handle_abort)

        self.hide_btn = QPushButton("✕")
        self.hide_btn.setFixedWidth(34)
        self.hide_btn.clicked.connect(self.hide)

        header.addWidget(self.dot_label)
        header.addWidget(self.title_label)
        header.addWidget(self.status_badge)
        header.addStretch()
        header.addWidget(self.speak_btn)
        header.addWidget(self.avatar_btn)
        header.addWidget(self.dash_btn)
        header.addWidget(self.abort_btn)
        header.addWidget(self.hide_btn)
        layout.addLayout(header)

        # Command Input Row
        cmd_row = QHBoxLayout()
        self.input_box = QLineEdit()
        self.input_box.setObjectName("CommandInput")
        self.input_box.setPlaceholderText(
            "اكتب أمرك لزين... (مثال: افتح كروم وشغل اليوتيوب، افتح إكسل، مين عملك؟)"
        )
        self.input_box.returnPressed.connect(self._submit_input)

        self.mic_btn = QPushButton("🎤 صوت")
        self.mic_btn.clicked.connect(self._handle_mic_click)

        self.send_btn = QPushButton("تنفيذ")
        self.send_btn.setObjectName("PrimaryBtn")
        self.send_btn.clicked.connect(self._submit_input)

        cmd_row.addWidget(self.input_box, stretch=1)
        cmd_row.addWidget(self.mic_btn)
        cmd_row.addWidget(self.send_btn)
        layout.addLayout(cmd_row)

        # Microphone Permission / Diagnostic Banner (hidden unless mic fails)
        self.mic_banner = QFrame()
        self.mic_banner.setObjectName("ConfirmCard")
        self.mic_banner.setVisible(False)
        mic_row = QHBoxLayout(self.mic_banner)
        self.mic_err_label = QLabel("")
        self.mic_err_label.setWordWrap(True)
        self.mic_perm_btn = QPushButton("🔓 فتح صلاحيات المايكروفون")
        self.mic_perm_btn.setObjectName("PrimaryBtn")
        self.mic_perm_btn.clicked.connect(
            lambda: self._on_open_mic_settings() if self._on_open_mic_settings else None
        )
        self.mic_dismiss_btn = QPushButton("✕")
        self.mic_dismiss_btn.setFixedWidth(30)
        self.mic_dismiss_btn.clicked.connect(lambda: self.mic_banner.setVisible(False))
        mic_row.addWidget(self.mic_err_label, stretch=1)
        mic_row.addWidget(self.mic_perm_btn)
        mic_row.addWidget(self.mic_dismiss_btn)
        layout.addWidget(self.mic_banner)

        # Confirmation Banner (hidden by default)
        self.confirm_card = QFrame()
        self.confirm_card.setObjectName("ConfirmCard")
        self.confirm_card.setVisible(False)
        confirm_layout = QVBoxLayout(self.confirm_card)
        self.confirm_label = QLabel("")
        self.confirm_label.setWordWrap(True)
        confirm_btns = QHBoxLayout()
        self.approve_btn = QPushButton("✓ موافقة وتنفيذ")
        self.approve_btn.setObjectName("PrimaryBtn")
        self.approve_btn.clicked.connect(lambda: self._resolve_confirm(True))
        self.reject_btn = QPushButton("✕ رفض")
        self.reject_btn.setObjectName("DangerBtn")
        self.reject_btn.clicked.connect(lambda: self._resolve_confirm(False))
        confirm_btns.addStretch()
        confirm_btns.addWidget(self.reject_btn)
        confirm_btns.addWidget(self.approve_btn)
        confirm_layout.addWidget(self.confirm_label)
        confirm_layout.addLayout(confirm_btns)
        layout.addWidget(self.confirm_card)

        # Live Chat & Activity Log
        self.chat_view = QTextEdit()
        self.chat_view.setReadOnly(True)
        self.chat_view.setPlaceholderText(
            "مرحباً! أنا زين — جاهز للتحكم في جهازك بالكامل من فتح البرامج والملفات والصوت والبحث."
        )
        layout.addWidget(self.chat_view, stretch=1)

        outer.addWidget(root)

    def _connect_signals(self) -> None:
        self.sig_connection.connect(self._on_connection_ui)
        self.sig_status.connect(self._on_status_ui)
        self.sig_token.connect(self._on_token_ui)
        self.sig_response.connect(self._on_response_ui)
        self.sig_confirm_request.connect(self._on_confirm_ui)
        self.sig_mic_state.connect(self._apply_mic_ui)
        self.sig_mic_error.connect(self._on_mic_error_ui)

    def _center_top(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = geo.x() + (geo.width() - self.width()) // 2
            y = geo.y() + 80
            self.move(x, y)

    def toggle_visibility(self) -> None:
        if self.isVisible():
            self.hide()
        else:
            self.show()
            self.raise_()
            self.activateWindow()
            self.input_box.setFocus()

    def set_speak_enabled(self, enabled: bool) -> None:
        self._speak_enabled = enabled
        self.speak_btn.blockSignals(True)
        self.speak_btn.setChecked(enabled)
        self.speak_btn.setText("🔊 نطق مفعّل" if enabled else "🔇 صامت")
        self.speak_btn.blockSignals(False)

    def _toggle_speak(self, checked: bool) -> None:
        self.set_speak_enabled(checked)
        if self._on_speak_changed:
            self._on_speak_changed(checked)

    def add_user_message(self, text: str) -> None:
        self._append_line("أنت", text, "#38BDF8")
        self._streaming_active = False

    def _submit_input(self) -> None:
        text = self.input_box.text().strip()
        if not text:
            return
        self.input_box.clear()
        self.add_user_message(text)
        self._on_send_command(text, self._speak_enabled)

    def _handle_mic_click(self) -> None:
        recording = self._on_toggle_voice()
        self._apply_mic_ui(recording)

    def _apply_mic_ui(self, recording: bool) -> None:
        if recording:
            self.mic_banner.setVisible(False)
            self.mic_btn.setObjectName("MicActiveBtn")
            self.mic_btn.setText("⏹ إيقاف التسجيل")
            self.status_badge.setText("جاري الاستماع...")
        else:
            self.mic_btn.setObjectName("")
            self.mic_btn.setText("🎤 صوت")
        self.mic_btn.style().unpolish(self.mic_btn)
        self.mic_btn.style().polish(self.mic_btn)

    def _on_mic_error_ui(self, err: str) -> None:
        self._apply_mic_ui(False)
        self.mic_err_label.setText(f"⚠ {err}")
        self.mic_banner.setVisible(True)
        self.status_badge.setText("تعذّر تشغيل المايكروفون")

    def _handle_abort(self) -> None:
        self._on_abort()
        self.confirm_card.setVisible(False)
        self.status_badge.setText("تم الإيقاف الطارئ")

    def _on_connection_ui(self, connected: bool, msg: str) -> None:
        self.dot_label.setStyleSheet(
            f"color: {'#22C55E' if connected else '#EF4444'}; font-size: 14px;"
        )
        self.status_badge.setText(msg)

    def _on_status_ui(self, state: str, detail: str) -> None:
        self.status_badge.setText(detail or state)
        if state == "transcribed" and detail:
            self._append_line("أنت (صوت)", detail, "#38BDF8")

    def _on_token_ui(self, token: str) -> None:
        if not self._streaming_active:
            self.chat_view.append("<b style='color:#22C55E'>زين:</b> ")
            self._streaming_active = True
        self.chat_view.insertPlainText(token)

    def _on_response_ui(self, text: str, _user_text: str) -> None:
        if self._streaming_active:
            self._streaming_active = False
            self.chat_view.append("")
        elif text:
            self._append_line("زين", text, "#22C55E")
        self.status_badge.setText("جاهز")

    def _on_confirm_ui(self, call_id: str, payload: dict[str, Any]) -> None:
        self._pending_confirm_id = call_id
        tool_name = payload.get("tool_name", "")
        risk = str(payload.get("risk", "")).upper()
        reason = payload.get("reason", "")
        args_str = json.dumps(payload.get("arguments") or {}, ensure_ascii=False)
        self.confirm_label.setText(
            f"⚠ طلب تأكيد ({risk}) — الأداة: {tool_name}\n"
            f"السبب: {reason}\n"
            f"المعاملات: {args_str}"
        )
        self.confirm_card.setVisible(True)
        self.show()
        self.raise_()
        self.activateWindow()

    def _resolve_confirm(self, approved: bool) -> None:
        if self._pending_confirm_id:
            self._on_confirm_reply(self._pending_confirm_id, approved)
            self._pending_confirm_id = None
        self.confirm_card.setVisible(False)

    def _append_line(self, speaker: str, text: str, color: str) -> None:
        safe = (
            text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace("\n", "<br>")
        )
        self.chat_view.append(f"<b style='color:{color}'>{speaker}:</b> {safe}")

    def mousePressEvent(self, event: Any) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: Any) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, _event: Any) -> None:
        self._drag_offset = None
