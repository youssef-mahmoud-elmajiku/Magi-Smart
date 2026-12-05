"""Fast deterministic intent parser for immediate Arabic & English desktop commands."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_MULTI_STEP_RE = re.compile(
    r"(?:\b(?:وبعدين|وبعدها|ثم|بعد\s+كده|and\s+then|then)\b|[,،]\s*(?=(?:افتح|افتحلي|شغل|شغلي|شغّل|ابحث|دور|اعمل|انشئ|أنشئ|اكتب|اقفل|قفل|أغلق|اغلق|غير|حول|اضبط|وطي|علي|علّي|زود|اكتم|كتم|فك|امسح|احذف|open|launch|start|play|search|type|create|close|switch)\b)|\s+و(?:افتح|اكتب|ابحث|اعمل|احفظ|اقفل|لخص|شغل|غير|حول|اضبط|وطي|علي)\b)",
    re.IGNORECASE,
)

_COMPOUND_SPLIT_RE = re.compile(
    r"\s+(?:وبعدين|وبعدها|ثم|بعد\s+كده|and\s+then|then)\s+|[,،]\s*(?=(?:افتح|افتحلي|شغل|شغلي|شغّل|ابحث|دور|اعمل|انشئ|أنشئ|اكتب|اقفل|قفل|أغلق|اغلق|غير|حول|اضبط|وطي|علي|علّي|زود|اكتم|كتم|فك|امسح|احذف|open|launch|start|play|search|type|create|close|switch)\b)|\s+و(?=(?:افتح|افتحلي|شغل|شغلي|شغّل|ابحث|دور|اعمل|انشئ|أنشئ|اكتب|اقفل|قفل|أغلق|اغلق|غير|حول|اضبط|وطي|علي|علّي|زود|اكتم|كتم|فك|امسح|احذف|open|launch|start|play|search|type|create|close|switch)\b)",
    re.IGNORECASE,
)

_CREATOR_RE = re.compile(
    r"(?:مين\s+(?:اللي\s+|الي\s+)?(?:عملك|صنعك|صممك|برمجك|طورك|اخترعك)|مين\s+(?:صانعك|مطورك|مخترعك|صاحبك|اللي\s+عاملك)|من\s+(?:صنعك|عملك|طورك|برمجك|أنشأك|انشأك)|who\s+(?:made|created|built|developed|programmed)\s+you|who\s+is\s+your\s+(?:creator|developer|maker|author))",
    re.IGNORECASE,
)

_WHO_ARE_YOU_RE = re.compile(
    r"^(?:انت\s+مين|أنت\s+مين|عرفني\s+بنفسك|عرفيني\s+بنفسك|اسمك\s+ايه|إسمك\s+إيه|مين\s+زين|who\s+are\s+you|what\s+is\s+your\s+name|introduce\s+yourself)[\s؟?!.]*$",
    re.IGNORECASE,
)

_GREETING_RE = re.compile(
    r"^(?:اهلا|أهلا|اهلاً|أهلاً|مرحبا|مرحباً|السلام\s+عليكم|ازيك|إزيك|ازيّك|عامل\s+ايه|عاملة\s+ايه|اخبارك\s+ايه|أخبارك\s+إيه|صباح\s+الخير|مساء\s+الخير|هاي|هلو|hi|hello|hey|good\s+(?:morning|afternoon|evening))(?:\s+يا\s+زين|\s+زين|\s+zayn)?[\s!؟?.]*$",
    re.IGNORECASE,
)

_AR_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670]")
_EDGE_PUNCT = " \t\r\n\"'.,،؟!?;؛:"

_POLITE_PREFIX_RE = re.compile(
    r"^(?:(?:لو\s+سمحت|من\s+فضلك|ممكن|تقدر|معلش|بعد\s+اذنك|بعد\s+إذنك|عاوز|عايز|ابغى|اريد|أريد|please|can\s+you|could\s+you|would\s+you)\s+)+",
    re.IGNORECASE,
)


def _norm_ar(text: str) -> str:
    clean = (text or "").strip(_EDGE_PUNCT)
    clean = _AR_DIACRITICS_RE.sub("", clean)
    clean = clean.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    clean = clean.replace("ى", "ي").replace("ة", "ه")
    return re.sub(r"\s+", " ", clean).lower()


def _prepare_command_text(text: str) -> str:
    """Strip trailing Whisper punctuation and optional polite conversational prefixes."""
    clean = re.sub(r"\s+", " ", (text or "").strip(_EDGE_PUNCT))
    clean = _POLITE_PREFIX_RE.sub("", clean).strip(_EDGE_PUNCT)
    # Normalize "تفتح الاكسل" / "تشغل اليوتيوب" after polite prefixes like "ممكن تفتح ..."
    clean = re.sub(r"^(?:تفتح|تفتحلي|افتح\s+لي)\s+", "افتح ", clean, flags=re.IGNORECASE)
    clean = re.sub(r"^(?:تشغل|تشغلي|تشغّل|شغل\s+لي)\s+", "شغل ", clean, flags=re.IGNORECASE)
    return clean.strip(_EDGE_PUNCT)


_WELL_KNOWN_SITES: dict[str, str] = {
    "يوتيوب": "https://www.youtube.com",
    "اليوتيوب": "https://www.youtube.com",
    "يتيوب": "https://www.youtube.com",
    "اليتيوب": "https://www.youtube.com",
    "يوتوب": "https://www.youtube.com",
    "اليوتوب": "https://www.youtube.com",
    "موقع اليوتيوب": "https://www.youtube.com",
    "youtube": "https://www.youtube.com",
    "جوجل": "https://www.google.com",
    "google": "https://www.google.com",
    "سوند كلود": "https://soundcloud.com",
    "ساوند كلاود": "https://soundcloud.com",
    "ساوندكلود": "https://soundcloud.com",
    "soundcloud": "https://soundcloud.com",
    "فيسبوك": "https://www.facebook.com",
    "الفيسبوك": "https://www.facebook.com",
    "فيس بوك": "https://www.facebook.com",
    "فيس": "https://www.facebook.com",
    "الفيس": "https://www.facebook.com",
    "facebook": "https://www.facebook.com",
    "انستجرام": "https://www.instagram.com",
    "انستا": "https://www.instagram.com",
    "instagram": "https://www.instagram.com",
    "تيك توك": "https://www.tiktok.com",
    "tiktok": "https://www.tiktok.com",
    "سبوتيفاي": "https://open.spotify.com",
    "spotify": "https://open.spotify.com",
    "واتساب": "https://web.whatsapp.com",
    "الواتساب": "https://web.whatsapp.com",
    "whatsapp": "https://web.whatsapp.com",
    "جيميل": "https://mail.google.com",
    "gmail": "https://mail.google.com",
    "جيت هاب": "https://github.com",
    "github": "https://github.com",
    "شات جي بي تي": "https://chatgpt.com",
    "chatgpt": "https://chatgpt.com",
}

_WELL_KNOWN_APP_ALIASES: dict[str, str] = {
    "الملفات": "explorer",
    "ملفات": "explorer",
    "مدير الملفات": "explorer",
    "مستكشف الملفات": "explorer",
    "file explorer": "explorer",
    "الحاسبة": "calc",
    "الحاسبه": "calc",
    "الالة الحاسبة": "calc",
    "الاله الحاسبه": "calc",
    "calculator": "calc",
    "الرسام": "mspaint",
    "paint": "mspaint",
    "الاعدادات": "ms-settings:",
    "settings": "ms-settings:",
    "نوتباد": "notepad",
    "المفكرة": "notepad",
    "المفكره": "notepad",
    "notepad": "notepad",
    "اكسل": "excel",
    "الاكسل": "excel",
    "اكسيل": "excel",
    "الاكسيل": "excel",
    "ايكسل": "excel",
    "اكسال": "excel",
    "برنامج اكسل": "excel",
    "برنامج الاكسل": "excel",
    "برنامج اكسيل": "excel",
    "برنامج الاكسيل": "excel",
    "برنامج ايكسل": "excel",
    "مايكروسوفت اكسل": "excel",
    "مايكروسوفت اكسيل": "excel",
    "microsoft excel": "excel",
    "office excel": "excel",
    "excel": "excel",
    "وورد": "winword",
    "الوورد": "winword",
    "الورد": "winword",
    "برنامج وورد": "winword",
    "برنامج الوورد": "winword",
    "مايكروسوفت وورد": "winword",
    "word": "winword",
    "بوربوينت": "powerpnt",
    "باوربوينت": "powerpnt",
    "البوربوينت": "powerpnt",
    "برنامج باوربوينت": "powerpnt",
    "powerpoint": "powerpnt",
    "task manager": "taskmgr",
    "taskmgr": "taskmgr",
    "مدير المهام": "taskmgr",
    "اداره المهام": "taskmgr",
    "تاسك مانجر": "taskmgr",
    "التاسك مانجر": "taskmgr",
    "taskbar": "ms-settings:taskbar",
    "تاسك بار": "ms-settings:taskbar",
    "التاسك بار": "ms-settings:taskbar",
    "شريط المهام": "ms-settings:taskbar",
    "اعدادات شريط المهام": "ms-settings:taskbar",
    "control panel": "control",
    "لوحه التحكم": "control",
    "لوحة التحكم": "control",
    "device manager": "devmgmt.msc",
    "اداره الاجهزه": "devmgmt.msc",
    "snipping tool": "snippingtool",
    "اداه القص": "snippingtool",
}

_OPEN_APP_RE = re.compile(
    r"^(?:افتح|افتحي|افتحلي|افتحيلي|شغل|شغلي|شغّل|شغّلي|هات|هاتي|وريني|خش\s+على|ادخل\s+على|open|launch|start)\s+(.+)$",
    re.IGNORECASE,
)
_CLOSE_APP_RE = re.compile(
    r"^(?:اقفل|قفل|أغلق|اغلق|close|quit|exit)\s+(.+)$",
    re.IGNORECASE,
)
_KILL_PROC_RE = re.compile(
    r"^(?:اوقف|أوقف|وقف|انهي|أنهي|kill|stop|terminate)\s+(?:عملية|برنامج|process)?\s*(.+)$",
    re.IGNORECASE,
)
_VOLUME_SET_RE = re.compile(
    r"^(?:خلي|اضبط|اجعل|set)?\s*(?:الصوت|volume)\s*(?:على|إلى|لـ|to)?\s*(\d{1,3})\s*%?$",
    re.IGNORECASE,
)
_VOLUME_UP_RE = re.compile(
    r"^(?:ارفع|علي|علّي|زود|volume\s*up|louder)(?:\s+الصوت)?$",
    re.IGNORECASE,
)
_VOLUME_DOWN_RE = re.compile(
    r"^(?:وطي|وطّي|اخفض|قلل|نزل|volume\s*down|quieter)(?:\s+الصوت)?$",
    re.IGNORECASE,
)
_MUTE_RE = re.compile(r"^(?:اكتم\s*الصوت|كتم\s*الصوت|صامت|mute)$", re.IGNORECASE)
_UNMUTE_RE = re.compile(r"^(?:فك\s*الكتم|الغي\s*الكتم|unmute)$", re.IGNORECASE)

_BRIGHT_SET_RE = re.compile(
    r"^(?:خلي|اضبط|set)?\s*(?:السطوع|الإضاءة|الاضاءة|brightness)\s*(?:على|إلى|to)?\s*(\d{1,3})\s*%?$",
    re.IGNORECASE,
)
_BRIGHT_UP_RE = re.compile(
    r"^(?:زود|ارفع|علي)\s*(?:السطوع|الإضاءة|الاضاءة)|brightness\s*up$",
    re.IGNORECASE,
)
_BRIGHT_DOWN_RE = re.compile(
    r"^(?:قلل|وطي|اخفض|نزل)\s*(?:السطوع|الإضاءة|الاضاءة)|brightness\s*down$",
    re.IGNORECASE,
)

_SCREENSHOT_RE = re.compile(
    r"^(?:(?:خد|التقط|صور|take)\s+)?(?:سكرين\s*شوت|لقطة\s*شاشة|لقطه\s*شاشه|screenshot)(?:\s+للشاشة)?$",
    re.IGNORECASE,
)
_STATUS_RE = re.compile(
    r"^(?:(?:ما\s*هو|ماهو|مهو|ايه\s*هو|كم|قد\s*ايه|اعرف|وريني|شوف)\s+)?(?:حالة\s*(?:الجهاز|الرام|الرامات|المعالج)|مواصفات\s*الجهاز|استهلاك\s*(?:الرام|الرامات|المعالج|الجهاز)|استهلك\s*(?:الرام|الرامات)|system\s*status|status)(?:\s+(?:حاليا|حالا|حالة|حاله|الان|الآن|دلوقتي))?$",
    re.IGNORECASE,
)
_LOCK_RE = re.compile(
    r"^(?:اقفل\s*الشاشة|قفل\s*الشاشة|lock\s*screen|lock\s*pc)$",
    re.IGNORECASE,
)
_SLEEP_RE = re.compile(r"^(?:نيم\s*الجهاز|وضع\s*السكون|sleep\s*pc)$", re.IGNORECASE)
_SHUTDOWN_RE = re.compile(
    r"^(?:اطفي\s*الجهاز|أطفئ\s*الجهاز|اغلق\s*الكمبيوتر|shutdown)$",
    re.IGNORECASE,
)
_RESTART_RE = re.compile(
    r"^(?:اعمل\s*ريستارت|اعد\s*تشغيل\s*الجهاز|أعد\s*تشغيل\s*الجهاز|restart)$",
    re.IGNORECASE,
)

_CREATE_FOLDER_RE = re.compile(
    r"^(?:اعمل|انشئ|أنشئ|create|make)\s+(?:مجلد|فولدر|folder)\s+(?:جديد\s+)?(?:باسم|اسمه|named|called)?\s*(.+)$",
    re.IGNORECASE,
)
_CREATE_FILE_RE = re.compile(
    r"^(?:اعمل|انشئ|أنشئ|create)\s+(?:ملف|file)\s+(?:جديد\s+)?(?:باسم|اسمه|named|called)?\s*(.+)$",
    re.IGNORECASE,
)
_TYPE_TEXT_RE = re.compile(r"^(?:اكتب|اكتبلي|type)\s+(.+)$", re.IGNORECASE)
_SEARCH_LOCAL_RE = re.compile(
    r"^(?:(?:دور|ابحث)\s+(?:في\s*الجهاز|في\s*الملفات|على\s*الجهاز)?\s*عن\s+(?:ملف\s+)?|find\s+file\s+)(.+)$",
    re.IGNORECASE,
)
_WEB_SEARCH_RE = re.compile(
    r"^(?:(?:ابحث|دور)\s+(?:في|على)\s+(?:جوجل|النت|الإنترنت|الانترنت|الويب)\s+عن|search\s+(?:web|google)\s+for|google)\s+(.+)$",
    re.IGNORECASE,
)
_OPEN_URL_RE = re.compile(
    r"^(?:افتح\s*(?:موقع|رابط)?|open\s*(?:url|site)?)\s+(https?://\S+|(?:www\.)?\S+\.[a-z]{2,}\S*)$",
    re.IGNORECASE,
)

_AUDIO_LIST_RE = re.compile(
    r"^(?:اعرض|اظهر|قائمة|ايه\s+هي|شوف)\s*(?:السماعات|اجهزة\s*الصوت|أجهزة\s*الصوت|البلوتوث|audio\s*devices|speakers)$",
    re.IGNORECASE,
)
_BLUETOOTH_AUDIO_RE = re.compile(
    r"(?:بلوتوث|بلتوث|سماعة|سماعه|bluetooth|speaker|headphone)",
    re.IGNORECASE,
)
_MEDIA_TRIGGER_RE = re.compile(
    r"(?:اغاني|أغاني|اغنية|أغنية|أغنيه|اغنيه|موسيقى|مزيكا|قران|قرآن|تلاوة|تلاوه|سورة|فيديو|فيلم|podcast|music|song|songs|track|tracks|playlist)",
    re.IGNORECASE,
)
_MEDIA_PREFIX_RE = re.compile(
    r"^(?:شغل|شغلي|شغّل|اسمع|اسمعني|هات|ابحث\s+عن|دور\s+على|play|listen\s+to)\s+(.+)$",
    re.IGNORECASE,
)
_SOUNDCLOUD_MEDIA_RE = re.compile(
    r"(?:سوند\s*كلود|ساوند\s*كلاود|ساوندكلود|soundcloud)",
    re.IGNORECASE,
)
_SPOTIFY_MEDIA_RE = re.compile(r"(?:سبوتيفاي|spotify)", re.IGNORECASE)


@dataclass
class FastPathMatch:
    """Represents a deterministic single-tool match bypassing LLM latency."""

    tool_name: str
    arguments: dict[str, Any]
    summary_ar: str


@dataclass
class FastPlan:
    """Deterministic multi-step or direct-reply plan bypassing LLM latency."""

    steps: list[FastPathMatch] = field(default_factory=list)
    direct_reply: str | None = None


def _is_english(text: str) -> bool:
    return not bool(re.search(r"[\u0600-\u06FF]", text or ""))


def _extract_bt_device_name(text: str) -> str | None:
    # Handle patterns like "اللي اسمو في البداية BT" or "اسمه BT" or "على بلوتوث BT"
    patterns = [
        r"(?:اسمه|اسمو|باسم|اسمها)\s+(?:في\s+البداية\s+|يبدا\s+بـ?\s*|يبدأ\s+بـ?\s*)?([A-Za-z0-9_\-\s]{2,30})",
        r"(?:بلوتوث|بلتوث|سماعة|سماعه|bluetooth|speaker|to)\s+([A-Za-z0-9_\-]{2,25})",
        r"\b(BT(?:\s+SPEAKER)?|soundcore(?:\s+K20i)?|airpods(?:\s+pro)?|speakers?)\b",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            cand = m.group(1).strip().strip('"').strip("'")
            if cand and cand.lower() not in {"اللي", "التي", "عن", "طريق", "في"}:
                return cand
    return None


def _extract_platform(text: str) -> tuple[str, str]:
    cleaned = text
    platform = "youtube"
    if _SOUNDCLOUD_MEDIA_RE.search(cleaned):
        platform = "soundcloud"
        cleaned = _SOUNDCLOUD_MEDIA_RE.sub("", cleaned)
    elif _SPOTIFY_MEDIA_RE.search(cleaned):
        platform = "spotify"
        cleaned = _SPOTIFY_MEDIA_RE.sub("", cleaned)
    cleaned = re.sub(
        r"(?:في\s*المتصفح|على\s*المتصفح|في|على|من|عن\s*طريق|بـ|شغل|شغلي|شغّل|ابحث|دور|عن|on|in)\s*$",
        "",
        cleaned.strip(),
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"^(?:في\s*المتصفح|على\s*المتصفح|في|على|من)\s+",
        "",
        cleaned.strip(),
        flags=re.IGNORECASE,
    )
    return platform, cleaned.strip()


def _match_single_action(clean: str) -> FastPathMatch | None:
    """Match a single action segment (without greeting/creator direct replies)."""
    if not clean:
        return None

    if m := _OPEN_URL_RE.match(clean):
        url = m.group(1)
        if not url.startswith(("http://", "https://")):
            url = f"https://{url}"
        return FastPathMatch("browser_open", {"url": url}, f"تم فتح الرابط {url}")

    if _AUDIO_LIST_RE.match(clean):
        return FastPathMatch(
            "set_audio_device", {"action": "list"}, "قائمة أجهزة الصوت المتاحة"
        )

    # Bluetooth / audio output switching
    if _BLUETOOTH_AUDIO_RE.search(clean):
        dev = _extract_bt_device_name(clean)
        if dev:
            return FastPathMatch(
                "set_audio_device",
                {"device_name": dev, "action": "switch"},
                f"تم تحويل الصوت إلى {dev}",
            )

    # Search SoundCloud / Spotify / YouTube media explicitly
    if _MEDIA_TRIGGER_RE.search(clean) or _SOUNDCLOUD_MEDIA_RE.search(clean) or _SPOTIFY_MEDIA_RE.search(clean):
        # Don't intercept if user is explicitly creating a file/folder or writing text
        if not re.match(r"^(?:اعمل|انشئ|أنشئ|اكتب|احذف|امسح|create|type|delete)\b", clean, re.IGNORECASE):
            platform, stripped = _extract_platform(clean)
            if m := _MEDIA_PREFIX_RE.match(stripped):
                query = m.group(1).strip()
            else:
                query = re.sub(
                    r"^(?:ابحث\s+(?:في\s+المتصفح\s+)?(?:على|عن)?\s*|شغل\s*)",
                    "",
                    stripped,
                    flags=re.IGNORECASE,
                ).strip()
            query = re.sub(r"^(?:عن|على|في)\s+", "", query).strip() or clean
            return FastPathMatch(
                "play_media",
                {"query": query, "platform": platform, "autoplay": True},
                f"تم تشغيل {query}",
            )

    if m := _WEB_SEARCH_RE.match(clean):
        return FastPathMatch(
            "web_search", {"query": m.group(1).strip()}, "تم البحث على الإنترنت"
        )

    if m := _SEARCH_LOCAL_RE.match(clean):
        return FastPathMatch(
            "search_local_files",
            {"query": m.group(1).strip()},
            "نتائج البحث في ملفات الجهاز",
        )

    if _SCREENSHOT_RE.match(clean):
        return FastPathMatch(
            "observe_screen",
            {"include_screenshot": True, "include_uia": False, "include_ocr_som": False},
            "تم التقاط لقطة شاشة",
        )

    if _STATUS_RE.match(clean):
        return FastPathMatch("get_system_status", {}, "حالة الجهاز الحالية")

    if _MUTE_RE.match(clean):
        return FastPathMatch("set_volume", {"mute": True}, "تم كتم الصوت")
    if _UNMUTE_RE.match(clean):
        return FastPathMatch("set_volume", {"mute": False}, "تم إلغاء كتم الصوت")
    if m := _VOLUME_SET_RE.match(clean):
        lvl = max(0, min(100, int(m.group(1))))
        return FastPathMatch("set_volume", {"level": lvl}, f"تم ضبط الصوت على {lvl}%")
    if _VOLUME_UP_RE.match(clean):
        return FastPathMatch("set_volume", {"delta": 15}, "تم رفع الصوت")
    if _VOLUME_DOWN_RE.match(clean):
        return FastPathMatch("set_volume", {"delta": -15}, "تم خفض الصوت")

    if m := _BRIGHT_SET_RE.match(clean):
        lvl = max(0, min(100, int(m.group(1))))
        return FastPathMatch(
            "set_brightness", {"level": lvl}, f"تم ضبط السطوع على {lvl}%"
        )
    if _BRIGHT_UP_RE.match(clean):
        return FastPathMatch("set_brightness", {"delta": 15}, "تم رفع السطوع")
    if _BRIGHT_DOWN_RE.match(clean):
        return FastPathMatch("set_brightness", {"delta": -15}, "تم خفض السطوع")

    if _LOCK_RE.match(clean):
        return FastPathMatch("power_action", {"action": "lock"}, "تم قفل الشاشة")
    if _SLEEP_RE.match(clean):
        return FastPathMatch("power_action", {"action": "sleep"}, "تم تفعيل وضع السكون")
    if _SHUTDOWN_RE.match(clean):
        return FastPathMatch("power_action", {"action": "shutdown"}, "إيقاف تشغيل الجهاز")
    if _RESTART_RE.match(clean):
        return FastPathMatch("power_action", {"action": "restart"}, "إعادة تشغيل الجهاز")

    if m := _CREATE_FOLDER_RE.match(clean):
        name = m.group(1).strip().strip('"').strip("'")
        path = name if ("\\" in name or "/" in name or ":" in name) else f"~/Desktop/{name}"
        return FastPathMatch("create_folder", {"path": path}, f"تم إنشاء المجلد {path}")

    if m := _CREATE_FILE_RE.match(clean):
        name = m.group(1).strip().strip('"').strip("'")
        if "محتوى" in name or "بداخل" in name or "containing" in name.lower():
            return None
        path = name if ("\\" in name or "/" in name or ":" in name) else f"~/Desktop/{name}"
        return FastPathMatch("create_file", {"path": path, "content": ""}, f"تم إنشاء الملف {path}")

    if m := _TYPE_TEXT_RE.match(clean):
        payload = m.group(1).strip()
        if any(
            marker in payload.lower()
            for marker in ("في ملف", "باسم", "بداخله", "بداخلها", "فيه", "فيها", "in file", "inside")
        ):
            return None
        return FastPathMatch("type_text", {"text": payload}, "تمت الكتابة")

    if m := _KILL_PROC_RE.match(clean):
        target = m.group(1).strip()
        if target:
            return FastPathMatch(
                "kill_process", {"target": target}, f"تم إيقاف {target}"
            )

    if m := _CLOSE_APP_RE.match(clean):
        target = m.group(1).strip()
        if target.lower() in {"الشاشة", "الجهاز", "الكمبيوتر", "screen", "pc"}:
            return None
        return FastPathMatch("close_app", {"app_name": target}, f"تم إغلاق {target}")

    if m := _OPEN_APP_RE.match(clean):
        target = m.group(1).strip(_EDGE_PUNCT)
        if target.startswith(("ملف ", "مجلد ", "فولدر ")):
            return None
        target_clean = re.sub(
            r"\s+(?:في|على)\s+(?:المتصفح|الكروم|كروم|ايدج|إيدج|browser|chrome|edge)$",
            "",
            target,
            flags=re.IGNORECASE,
        ).strip(_EDGE_PUNCT)
        target_clean = re.sub(r"^الـ?\s+(?=[A-Za-z])", "", target_clean).strip(_EDGE_PUNCT)
        norm_clean = _norm_ar(target_clean)
        norm_raw = _norm_ar(target)
        site_url = (
            _WELL_KNOWN_SITES.get(norm_clean)
            or _WELL_KNOWN_SITES.get(norm_raw)
            or _WELL_KNOWN_SITES.get(target_clean.lower())
            or _WELL_KNOWN_SITES.get(target.lower())
        )
        if site_url:
            return FastPathMatch("browser_open", {"url": site_url}, f"تم فتح {target_clean}")
        mapped_app = (
            _WELL_KNOWN_APP_ALIASES.get(norm_clean)
            or _WELL_KNOWN_APP_ALIASES.get(norm_raw)
            or _WELL_KNOWN_APP_ALIASES.get(target_clean.lower())
            or _WELL_KNOWN_APP_ALIASES.get(target.lower())
        )
        if mapped_app:
            return FastPathMatch("open_app", {"query": mapped_app}, f"تم فتح {target_clean}")
        return FastPathMatch("open_app", {"query": target_clean or target}, f"تم فتح {target_clean or target}")

    return None


def match_fast_path(text: str) -> FastPathMatch | None:
    """Return a FastPathMatch if the prompt maps unambiguously to one tool."""
    clean = _prepare_command_text(text)
    if not clean or _MULTI_STEP_RE.search(clean):
        return None
    return _match_single_action(clean)


def match_fast_path_plan(
    text: str, identity: dict[str, Any] | None = None
) -> FastPlan | None:
    """Return a zero-LLM FastPlan for direct replies, single intents, or compound commands."""
    clean = _prepare_command_text(text)
    if not clean:
        return None

    ident = identity or {}
    name_ar = str(ident.get("name_ar") or "زين")
    name_en = str(ident.get("name_en") or "Zayn")
    creator_ar = str(ident.get("creator_ar") or "يوسف محمود (ELMajiku Code)")
    creator_en = str(ident.get("creator_en") or "Youssef Mahemoud (ELMajiku Code)")

    if _CREATOR_RE.search(clean):
        if _is_english(clean):
            return FastPlan(
                direct_reply=f"I was created and developed by {creator_en}. I'm {name_en}, your 3D intelligent desktop assistant!"
            )
        return FastPlan(
            direct_reply=f"اللي عملني وصممني هو {creator_ar}! أنا {name_ar}، مساعدك الذكي على الويندوز."
        )

    if _WHO_ARE_YOU_RE.match(clean):
        if _is_english(clean):
            return FastPlan(
                direct_reply=f"I'm {name_en}, your intelligent 3D desktop companion created by {creator_en}."
            )
        return FastPlan(
            direct_reply=f"أنا {name_ar}، مساعدك الشخصي الذكي ثلاثي الأبعاد للتحكم في جهازك، ومن تطوير {creator_ar}."
        )

    if _GREETING_RE.match(clean):
        if _is_english(clean):
            return FastPlan(
                direct_reply=f"Hey there! I'm {name_en}, ready to help you right away."
            )
        return FastPlan(
            direct_reply=f"أهلاً بك يا بطل! أنا {name_ar} وجاهز أنفذ أي أمر تطلبه فوراً."
        )

    # Single deterministic command
    if not _MULTI_STEP_RE.search(clean):
        single = _match_single_action(clean)
        return FastPlan(steps=[single]) if single else None

    # Special case: "شغل الاغاني عن طريق البلتوث اللي اسمو في البداية BT"
    if _BLUETOOTH_AUDIO_RE.search(clean) and _MEDIA_TRIGGER_RE.search(clean):
        dev = _extract_bt_device_name(clean)
        if dev:
            steps = [
                FastPathMatch(
                    "set_audio_device",
                    {"device_name": dev, "action": "switch"},
                    f"تم تحويل الصوت إلى {dev}",
                )
            ]
            # Check if a specific song/topic beyond generic "الاغاني/اغاني" was requested
            stripped = re.sub(
                r"(?:عن\s+طريق|على|من|بالـ?|البلوتوث|البلتوث|بلوتوث|بلتوث|اللي\s+اسمو.*|اللي\s+اسمه.*|شغل|شغلي|الاغاني|الأغاني|اغاني|أغاني)",
                " ",
                clean,
                flags=re.IGNORECASE,
            ).strip()
            if len(stripped) >= 3:
                steps.append(
                    FastPathMatch(
                        "play_media",
                        {"query": stripped, "platform": "youtube", "autoplay": True},
                        f"تم تشغيل {stripped}",
                    )
                )
            return FastPlan(steps=steps)

    # Split compound command deterministically ("افتح كروم وشغل اليوتيوب", "افتح نوتباد واكتب مرحبا")
    parts = [p.strip() for p in _COMPOUND_SPLIT_RE.split(clean) if p and p.strip()]
    if len(parts) < 2:
        return None

    # Handle "ابحث في المتصفح على سوند كلود وشغل اغاني حزينة"
    if len(parts) == 2 and _SOUNDCLOUD_MEDIA_RE.search(parts[0]) and _MEDIA_TRIGGER_RE.search(parts[1]):
        _, query = _extract_platform(parts[1])
        query = re.sub(r"^(?:شغل|شغلي|شغّل)\s+", "", query, flags=re.IGNORECASE).strip() or parts[1]
        return FastPlan(
            steps=[
                FastPathMatch(
                    "play_media",
                    {"query": query, "platform": "soundcloud", "autoplay": True},
                    f"تم تشغيل {query} على SoundCloud",
                )
            ]
        )

    matched_steps: list[FastPathMatch] = []
    for part in parts:
        # Don't turn dependent anaphora ("بداخله / احفظهم / لخصه") into naive actions; let LLM handle
        if re.search(
            r"(?:احفظهم|لخص|تلخيص|بداخله|بداخلها|summarize|save\s+them|inside\s+it)",
            part,
            re.IGNORECASE,
        ):
            return None
        step = _match_single_action(part)
        if step is None:
            return None
        matched_steps.append(step)

    return FastPlan(steps=matched_steps) if matched_steps else None
