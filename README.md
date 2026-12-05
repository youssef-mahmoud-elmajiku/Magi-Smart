# Magi (ماجي) — AI Desktop Control System

نظام مساعد ذكي متكامل للتحكم في نظام **Windows 11**، يعمل عقله (الذكاء الاصطناعي، النماذج اللغوية، الصوت، الذاكرة، والبحث) بالكامل داخل **Ubuntu (WSL2)**، بينما تعمل واجهته ومنفذه أصلياً على **Windows 11**.

## المعمارية
- **`shared/`**: عقود الاتصال (WebSocket JSON-RPC) وسياسات الأمان ومواصفات الأدوات المشتركة.
- **`magi-brain/`**: خادم العقل داخل Ubuntu WSL2 (`FastAPI` + `Ollama`/Cloud + `Fast-Path` + `ReAct Planner` + `faster-whisper` + `Piper/Edge TTS` + `SQLite` + `Web Search`).
- **`magi-win/`**: واجهة المستخدم ومنفذ الويندوز (`PySide6` Overlay & Tray + `UIA/OCR Vision` + التحكم في البرامج والملفات والكتابة العربية وإعدادات النظام والمتصفح).
- **`scripts/`**: سكريبتات التجهيز والتشغيل والاختبار لـ Ubuntu و Windows.

## التشغيل السريع
1. تهيئة بيئة Ubuntu (مرة واحدة):
   ```powershell
   wsl -d Ubuntu -- bash /mnt/e/pro/smart/scripts/setup_ubuntu.sh
   ```
2. تهيئة بيئة Windows (مرة واحدة):
   ```powershell
   .\scripts\setup_windows.ps1
   ```
3. تشغيل ماجي:
   ```powershell
   .\magi-win\scripts\launch_magi.ps1
   ```
4. الاختصار الافتراضي لفتح شريط الأوامر العائم: `Ctrl + Alt + M` (وللأمر الصوتي `Ctrl + Alt + V`، وإيقاف الطوارئ السريع: `Esc` ثلاث مرات).
5. أو عبر النقر المزدوج مباشرة على `Run_Magi.bat` في المجلد الرئيسي.
