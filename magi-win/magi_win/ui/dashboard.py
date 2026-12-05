"""Full Control Center dashboard window (History, Audit Log, AI Settings, Macros)."""

from __future__ import annotations

import json
from typing import Any, Callable

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from magi_win.ui.theme import MAGI_STYLESHEET


class MagiDashboardWindow(QWidget):
    """Settings, task history, security audit log, and macro management center."""

    def __init__(
        self,
        *,
        fetch_json: Callable[[str], dict[str, Any]],
        post_json: Callable[[str, dict[str, Any]], dict[str, Any]],
        on_run_macro: Callable[[str], None],
    ) -> None:
        super().__init__()
        self._fetch_json = fetch_json
        self._post_json = post_json
        self._on_run_macro = on_run_macro

        self.setObjectName("DashboardRoot")
        self.setWindowTitle("Zayn Control Center · مركز تحكم زين")
        self.resize(860, 560)
        self.setStyleSheet(MAGI_STYLESHEET)

        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()

        # Tab 1: History & Audit Log
        hist_tab = QWidget()
        hist_layout = QVBoxLayout(hist_tab)
        refresh_btn = QPushButton("↻ تحديث السجل")
        refresh_btn.clicked.connect(self.refresh_history)
        hist_layout.addWidget(refresh_btn)

        self.audit_table = QTableWidget(0, 5)
        self.audit_table.setHorizontalHeaderLabels(
            ["الوقت", "الأداة", "الخطورة", "النتيجة", "التفاصيل"]
        )
        self.audit_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        hist_layout.addWidget(self.audit_table)
        self.tabs.addTab(hist_tab, "سجل الأمان والمهام")

        # Tab 2: AI & Voice Settings
        cfg_tab = QWidget()
        cfg_layout = QVBoxLayout(cfg_tab)
        form = QFormLayout()

        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["local", "hybrid", "cloud"])
        self.creator_edit = QLineEdit("يوسف محمود (ELMajiku Code)")
        self.text_model_edit = QLineEdit("qwen2.5:3b")
        self.vision_model_edit = QLineEdit("moondream:latest")
        self.tts_combo = QComboBox()
        self.tts_combo.addItems(["edge", "piper"])
        self.speak_chk = QCheckBox("نطق ردود زين صوتياً تلقائياً")
        self.speak_chk.setChecked(True)
        self.hands_free_chk = QCheckBox('تفعيل النداء الصوتي التلقائي ("يا زين") بدون الضغط على زر')
        self.hands_free_chk.setChecked(True)
        self.roam_chk = QCheckBox("حركة الشخصية الـ 3D على الشاشة تلقائياً")
        self.roam_chk.setChecked(True)
        self.avatar_style_combo = QComboBox()
        self.avatar_style_combo.addItems(["zayn", "robot"])
        self.confirm_med_chk = QCheckBox("طلب تأكيد للمهام المتوسطة (إغلاق برامج / نقل)")
        self.confirm_crit_chk = QCheckBox("طلب تأكيد للمهام الحرجة (حذف / إيقاف عمليات / إطفاء)")
        self.confirm_crit_chk.setChecked(True)

        self.cloud_preset_combo = QComboBox()
        self.cloud_preset_combo.addItems(
            [
                "مخصص / يدوي",
                "Groq Cloud (الأسرع + 0 رام + مجاني)",
                "Google Gemini API (OpenAI Compat)",
                "OpenAI (GPT-4o-mini)",
                "محلي فقط (Ollama بدون إنترنت)",
            ]
        )
        self.cloud_preset_combo.currentIndexChanged.connect(self._apply_cloud_preset)
        self.cloud_enabled_chk = QCheckBox("تفعيل API السحابي السريع (يوفر الرام ويجيب في ثانية)")
        self.cloud_url_edit = QLineEdit("https://api.groq.com/openai/v1")
        self.cloud_model_edit = QLineEdit("llama-3.3-70b-versatile")
        self.cloud_key_edit = QLineEdit()
        self.cloud_key_edit.setEchoMode(QLineEdit.EchoMode.PasswordEchoOnEdit)
        self.cloud_key_edit.setPlaceholderText("أدخل مفتاح API (أو اتركه فارغاً للإبقاء على المفتاح المحفوظ)")

        form.addRow("المطوّر / الصانع (هوية زين):", self.creator_edit)
        form.addRow("وضع الذكاء الاصطناعي:", self.mode_combo)
        form.addRow("إعداد سريع للـ API:", self.cloud_preset_combo)
        form.addRow("نموذج المحادثة المحلي (Ollama):", self.text_model_edit)
        form.addRow("نموذج الرؤية المحلي:", self.vision_model_edit)
        form.addRow("محرك النطق (TTS):", self.tts_combo)
        form.addRow("", self.speak_chk)
        form.addRow("", self.hands_free_chk)
        form.addRow("", self.roam_chk)
        form.addRow("شكل الشخصية:", self.avatar_style_combo)
        form.addRow("", self.confirm_med_chk)
        form.addRow("", self.confirm_crit_chk)
        form.addRow("", self.cloud_enabled_chk)
        form.addRow("رابط الـ API:", self.cloud_url_edit)
        form.addRow("نموذج الـ API:", self.cloud_model_edit)
        form.addRow("مفتاح الـ API (Key):", self.cloud_key_edit)
        cfg_layout.addLayout(form)

        save_row = QHBoxLayout()
        mic_check_btn = QPushButton("🎤 فحص المايك / الصلاحيات")
        mic_check_btn.clicked.connect(self._check_mic_dialog)
        load_cfg_btn = QPushButton("تحميل الإعدادات الحالية")
        load_cfg_btn.clicked.connect(self.load_settings)
        save_cfg_btn = QPushButton("حفظ في Ubuntu Brain")
        save_cfg_btn.setObjectName("PrimaryBtn")
        save_cfg_btn.clicked.connect(self.save_settings)
        save_row.addWidget(mic_check_btn)
        save_row.addStretch()
        save_row.addWidget(load_cfg_btn)
        save_row.addWidget(save_cfg_btn)
        cfg_layout.addLayout(save_row)
        cfg_layout.addStretch()
        self.tabs.addTab(cfg_tab, "النماذج والإعدادات")

        # Tab 3: Macros
        macro_tab = QWidget()
        macro_layout = QVBoxLayout(macro_tab)
        macro_top = QHBoxLayout()
        refresh_macros_btn = QPushButton("↻ تحديث الماكرو")
        refresh_macros_btn.clicked.connect(self.refresh_macros)
        macro_top.addWidget(QLabel("الأوامر المتكررة المحفوظة (Macros):"))
        macro_top.addStretch()
        macro_top.addWidget(refresh_macros_btn)
        macro_layout.addLayout(macro_top)

        self.macros_table = QTableWidget(0, 3)
        self.macros_table.setHorizontalHeaderLabels(["الاسم", "كلمات التشغيل", "الخطوات"])
        self.macros_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        macro_layout.addWidget(self.macros_table)

        run_macro_btn = QPushButton("▶ تشغيل الماكرو المحدد")
        run_macro_btn.setObjectName("PrimaryBtn")
        run_macro_btn.clicked.connect(self._run_selected_macro)
        macro_layout.addWidget(run_macro_btn)
        self.tabs.addTab(macro_tab, "الأتمتة (Macros)")

        layout.addWidget(self.tabs)

    def show_and_refresh(self) -> None:
        self.show()
        self.raise_()
        self.activateWindow()
        self.refresh_history()
        self.load_settings()
        self.refresh_macros()

    def refresh_history(self) -> None:
        try:
            data = self._fetch_json("/api/history")
        except Exception:
            return
        rows = data.get("audit") or []
        self.audit_table.setRowCount(len(rows))
        for i, entry in enumerate(rows):
            self.audit_table.setItem(i, 0, QTableWidgetItem(str(entry.get("created_at", ""))[:19]))
            self.audit_table.setItem(i, 1, QTableWidgetItem(str(entry.get("tool_name", ""))))
            self.audit_table.setItem(i, 2, QTableWidgetItem(str(entry.get("risk_level", ""))))
            status = "نجح" if entry.get("success") else "فشل/مرفوض"
            self.audit_table.setItem(i, 3, QTableWidgetItem(status))
            self.audit_table.setItem(i, 4, QTableWidgetItem(str(entry.get("output_summary", ""))))

    def load_settings(self) -> None:
        try:
            cfg = (self._fetch_json("/api/config")).get("config") or {}
        except Exception:
            return
        llm = cfg.get("llm") or {}
        voice = cfg.get("voice") or {}
        safety = cfg.get("safety") or {}
        identity = cfg.get("identity") or {}
        ui_cfg = cfg.get("ui") or {}
        cloud = llm.get("cloud_fallback") or {}

        self.creator_edit.setText(str(identity.get("creator_ar", "يوسف محمود (ELMajiku Code)")))
        self.mode_combo.setCurrentText(str(llm.get("mode", "local")))
        self.text_model_edit.setText(str(llm.get("text_model", "qwen2.5:3b")))
        self.vision_model_edit.setText(str(llm.get("vision_model", "moondream:latest")))
        self.tts_combo.setCurrentText(str(voice.get("tts_engine", "edge")))
        self.speak_chk.setChecked(bool(voice.get("speak_responses", True)))
        self.hands_free_chk.setChecked(bool(voice.get("hands_free", True)))
        self.roam_chk.setChecked(bool(ui_cfg.get("avatar_roaming", True)))
        style = str(ui_cfg.get("avatar_model", "zayn"))
        if style == "brunette":
            style = "zayn"
        self.avatar_style_combo.setCurrentText(style)
        self.confirm_med_chk.setChecked(bool(safety.get("confirm_medium", False)))
        self.confirm_crit_chk.setChecked(bool(safety.get("confirm_critical", True)))
        self.cloud_enabled_chk.setChecked(bool(cloud.get("enabled", False)))
        self.cloud_url_edit.setText(str(cloud.get("base_url", "https://api.groq.com/openai/v1")))
        self.cloud_model_edit.setText(str(cloud.get("model", "llama-3.3-70b-versatile")))
        self.cloud_key_edit.clear()
        if cloud.get("has_api_key") or cloud.get("api_key"):
            self.cloud_key_edit.setPlaceholderText("•••••••• (مفتاح API محفوظ بالفعل)")
        else:
            self.cloud_key_edit.setPlaceholderText("أدخل مفتاح API (مثل gsk_... لـ Groq أو AIza... لـ Gemini)")

    def _apply_cloud_preset(self, index: int) -> None:
        if index == 1:  # Groq
            self.mode_combo.setCurrentText("cloud")
            self.cloud_enabled_chk.setChecked(True)
            self.cloud_url_edit.setText("https://api.groq.com/openai/v1")
            self.cloud_model_edit.setText("llama-3.3-70b-versatile")
        elif index == 2:  # Gemini
            self.mode_combo.setCurrentText("cloud")
            self.cloud_enabled_chk.setChecked(True)
            self.cloud_url_edit.setText("https://generativelanguage.googleapis.com/v1beta/openai")
            self.cloud_model_edit.setText("gemini-2.5-flash")
        elif index == 3:  # OpenAI
            self.mode_combo.setCurrentText("cloud")
            self.cloud_enabled_chk.setChecked(True)
            self.cloud_url_edit.setText("https://api.openai.com/v1")
            self.cloud_model_edit.setText("gpt-4o-mini")
        elif index == 4:  # Local
            self.mode_combo.setCurrentText("local")
            self.cloud_enabled_chk.setChecked(False)

    def save_settings(self) -> None:
        cloud_updates: dict[str, Any] = {
            "enabled": self.cloud_enabled_chk.isChecked(),
            "base_url": self.cloud_url_edit.text().strip(),
            "model": self.cloud_model_edit.text().strip(),
        }
        new_key = self.cloud_key_edit.text().strip()
        if new_key:
            cloud_updates["api_key"] = new_key
        updates = {
            "identity": {
                "name_ar": "زين",
                "name_en": "Zayn",
                "creator_ar": self.creator_edit.text().strip() or "يوسف محمود (ELMajiku Code)",
            },
            "ui": {
                "avatar_roaming": self.roam_chk.isChecked(),
                "avatar_model": self.avatar_style_combo.currentText(),
            },
            "llm": {
                "mode": self.mode_combo.currentText(),
                "text_model": self.text_model_edit.text().strip(),
                "vision_model": self.vision_model_edit.text().strip(),
                "cloud_fallback": cloud_updates,
            },
            "voice": {
                "tts_engine": self.tts_combo.currentText(),
                "speak_responses": self.speak_chk.isChecked(),
                "hands_free": self.hands_free_chk.isChecked(),
            },
            "safety": {
                "confirm_medium": self.confirm_med_chk.isChecked(),
                "confirm_critical": self.confirm_crit_chk.isChecked(),
            },
        }
        try:
            self._post_json("/api/config", updates)
            self.cloud_key_edit.clear()
            QMessageBox.information(self, "زين · Zayn", "تم حفظ الإعدادات وتحديث عقل زين بنجاح.")
        except Exception as exc:
            QMessageBox.warning(self, "زين · Zayn", f"تعذّر حفظ الإعدادات: {exc}")

    def _check_mic_dialog(self) -> None:
        from magi_win.audio.audio_io import check_microphone_permission, open_mic_privacy_settings

        res = check_microphone_permission()
        if res.get("ok"):
            QMessageBox.information(
                self,
                "فحص المايكروفون",
                f"المايكروفون يعمل وصلاحياته مفعّلة!\nالجهاز الافتراضي: {res.get('device_name', 'غير معروف')}",
            )
            return
        reply = QMessageBox.warning(
            self,
            "صلاحيات المايكروفون",
            f"{res.get('error')}\n\nهل تريد فتح إعدادات المايكروفون في ويندوز الآن؟",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            open_mic_privacy_settings()

    def refresh_macros(self) -> None:
        try:
            macros = (self._fetch_json("/api/macros")).get("macros") or []
        except Exception:
            return
        self.macros_table.setRowCount(len(macros))
        for i, m in enumerate(macros):
            self.macros_table.setItem(i, 0, QTableWidgetItem(str(m.get("name", ""))))
            self.macros_table.setItem(i, 1, QTableWidgetItem(", ".join(m.get("triggers") or [])))
            self.macros_table.setItem(i, 2, QTableWidgetItem(json.dumps(m.get("steps") or [], ensure_ascii=False)))

    def _run_selected_macro(self) -> None:
        row = self.macros_table.currentRow()
        if row < 0:
            return
        item = self.macros_table.item(row, 0)
        if item and item.text():
            self._on_run_macro(item.text())
