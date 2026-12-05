"""Canonical tool catalog shared by the Ubuntu Brain LLM and Windows Executor."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from magi_shared.safety import RiskLevel


@dataclass(frozen=True)
class ToolSpec:
    """Definition of a single executable Magi tool."""

    name: str
    target: str  # "windows" or "ubuntu"
    category: str
    default_risk: RiskLevel
    description: str
    parameters: dict[str, Any]


TOOL_SPECS: tuple[ToolSpec, ...] = (
    # --- Apps & Processes ---
    ToolSpec(
        name="open_app",
        target="windows",
        category="apps",
        default_risk=RiskLevel.LOW,
        description="Launch a Windows application by name or alias (e.g., chrome, notepad, vscode, calculator, كروم, المفكرة).",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "App name, executable, or Arabic/English alias."},
                "args": {"type": "array", "items": {"type": "string"}, "description": "Optional launch arguments."},
            },
            "required": ["query"],
        },
    ),
    ToolSpec(
        name="close_app",
        target="windows",
        category="apps",
        default_risk=RiskLevel.MEDIUM,
        description="Gracefully close a running Windows application by name or window title.",
        parameters={
            "type": "object",
            "properties": {
                "app_name": {"type": "string", "description": "Application or process name."},
                "force": {"type": "boolean", "description": "Force close if graceful close fails.", "default": False},
            },
            "required": ["app_name"],
        },
    ),
    ToolSpec(
        name="list_processes",
        target="windows",
        category="apps",
        default_risk=RiskLevel.SAFE,
        description="List running Windows processes with PID, CPU, and memory usage.",
        parameters={
            "type": "object",
            "properties": {
                "filter_name": {"type": "string", "description": "Optional substring to filter process names."},
                "top_n": {"type": "integer", "description": "Max processes to return.", "default": 20},
            },
        },
    ),
    ToolSpec(
        name="kill_process",
        target="windows",
        category="apps",
        default_risk=RiskLevel.CRITICAL,
        description="Terminate a process by PID or exact process name.",
        parameters={
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Process PID (as string) or executable name."},
                "force": {"type": "boolean", "default": True},
            },
            "required": ["target"],
        },
    ),
    ToolSpec(
        name="run_command",
        target="windows",
        category="system",
        default_risk=RiskLevel.CRITICAL,
        description="Execute a PowerShell or CMD command on Windows.",
        parameters={
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "Command line to run."},
                "shell": {"type": "string", "enum": ["powershell", "cmd"], "default": "powershell"},
                "timeout_sec": {"type": "integer", "default": 30},
            },
            "required": ["command"],
        },
    ),
    # --- Files & Automated Typing ---
    ToolSpec(
        name="create_file",
        target="windows",
        category="files",
        default_risk=RiskLevel.LOW,
        description="Create a text/markdown/code file on Windows with optional content.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Target file path (supports ~ and Desktop/Documents shortcuts)."},
                "content": {"type": "string", "default": ""},
                "overwrite": {"type": "boolean", "default": False},
            },
            "required": ["path"],
        },
    ),
    ToolSpec(
        name="read_file",
        target="windows",
        category="files",
        default_risk=RiskLevel.SAFE,
        description="Read text content from a local file on Windows.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "max_chars": {"type": "integer", "default": 8000},
            },
            "required": ["path"],
        },
    ),
    ToolSpec(
        name="create_folder",
        target="windows",
        category="files",
        default_risk=RiskLevel.LOW,
        description="Create a directory (including missing parent directories) on Windows.",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    ),
    ToolSpec(
        name="move_or_rename",
        target="windows",
        category="files",
        default_risk=RiskLevel.MEDIUM,
        description="Move or rename a file or folder on Windows.",
        parameters={
            "type": "object",
            "properties": {
                "src": {"type": "string"},
                "dst": {"type": "string"},
            },
            "required": ["src", "dst"],
        },
    ),
    ToolSpec(
        name="delete_path",
        target="windows",
        category="files",
        default_risk=RiskLevel.CRITICAL,
        description="Delete a file or folder (moves to Recycle Bin by default).",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "to_recycle_bin": {"type": "boolean", "default": True},
            },
            "required": ["path"],
        },
    ),
    ToolSpec(
        name="list_directory",
        target="windows",
        category="files",
        default_risk=RiskLevel.SAFE,
        description="List files and folders inside a directory on Windows.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "default": "~"},
                "pattern": {"type": "string", "description": "Optional glob pattern such as *.pdf"},
            },
        },
    ),
    ToolSpec(
        name="create_office_doc",
        target="windows",
        category="files",
        default_risk=RiskLevel.LOW,
        description="Create a Word (.docx) or Excel (.xlsx) document from structured content.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "doc_type": {"type": "string", "enum": ["docx", "xlsx"]},
                "title": {"type": "string", "default": ""},
                "body": {"type": "string", "description": "Text content for docx.", "default": ""},
                "rows": {
                    "type": "array",
                    "items": {"type": "array", "items": {"type": "string"}},
                    "description": "Table rows for xlsx.",
                },
            },
            "required": ["path", "doc_type"],
        },
    ),
    ToolSpec(
        name="type_text",
        target="windows",
        category="files",
        default_risk=RiskLevel.LOW,
        description="Type Arabic or English text directly into the active window or a named window.",
        parameters={
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "window_title": {"type": "string", "description": "Optional target window title to focus first."},
                "press_enter": {"type": "boolean", "default": False},
            },
            "required": ["text"],
        },
    ),
    ToolSpec(
        name="press_hotkey",
        target="windows",
        category="vision",
        default_risk=RiskLevel.LOW,
        description="Send a keyboard shortcut (e.g., ['ctrl', 's'], ['alt', 'tab']).",
        parameters={
            "type": "object",
            "properties": {
                "keys": {"type": "array", "items": {"type": "string"}},
                "window_title": {"type": "string"},
            },
            "required": ["keys"],
        },
    ),
    # --- System Settings ---
    ToolSpec(
        name="set_volume",
        target="windows",
        category="system",
        default_risk=RiskLevel.LOW,
        description="Set Windows master volume (0-100), adjust by delta, or mute/unmute.",
        parameters={
            "type": "object",
            "properties": {
                "level": {"type": "integer", "minimum": 0, "maximum": 100},
                "delta": {"type": "integer", "description": "Relative volume change such as +15 or -15."},
                "mute": {"type": "boolean"},
            },
        },
    ),
    ToolSpec(
        name="set_brightness",
        target="windows",
        category="system",
        default_risk=RiskLevel.LOW,
        description="Set screen brightness (0-100) or adjust by delta.",
        parameters={
            "type": "object",
            "properties": {
                "level": {"type": "integer", "minimum": 0, "maximum": 100},
                "delta": {"type": "integer"},
            },
        },
    ),
    ToolSpec(
        name="toggle_network",
        target="windows",
        category="system",
        default_risk=RiskLevel.MEDIUM,
        description="Enable or disable Wi-Fi or Bluetooth adapter on Windows.",
        parameters={
            "type": "object",
            "properties": {
                "adapter": {"type": "string", "enum": ["wifi", "bluetooth"]},
                "enabled": {"type": "boolean"},
            },
            "required": ["adapter", "enabled"],
        },
    ),
    ToolSpec(
        name="get_system_status",
        target="windows",
        category="system",
        default_risk=RiskLevel.SAFE,
        description="Get CPU, RAM, battery, volume, and active window details.",
        parameters={"type": "object", "properties": {}},
    ),
    ToolSpec(
        name="clipboard_action",
        target="windows",
        category="system",
        default_risk=RiskLevel.LOW,
        description="Get or set the Windows clipboard text.",
        parameters={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["get", "set"]},
                "text": {"type": "string"},
            },
            "required": ["action"],
        },
    ),
    ToolSpec(
        name="power_action",
        target="windows",
        category="system",
        default_risk=RiskLevel.CRITICAL,
        description="Lock, sleep, restart, or shut down the Windows PC.",
        parameters={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["lock", "sleep", "restart", "shutdown"]},
            },
            "required": ["action"],
        },
    ),
    ToolSpec(
        name="set_audio_device",
        target="windows",
        category="system",
        default_risk=RiskLevel.LOW,
        description="List or switch Windows default audio playback device (e.g., Bluetooth speaker 'BT', headphones, Speakers).",
        parameters={
            "type": "object",
            "properties": {
                "device_name": {"type": "string", "description": "Partial device name such as 'BT', 'soundcore', or 'Speakers'."},
                "action": {"type": "string", "enum": ["switch", "list", "connect_bluetooth"], "default": "switch"},
            },
        },
    ),
    ToolSpec(
        name="play_media",
        target="windows",
        category="browser",
        default_risk=RiskLevel.LOW,
        description="Search and play songs, music, Quran, or videos directly on YouTube, SoundCloud, or Spotify.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Song, artist, video, or topic to play."},
                "platform": {"type": "string", "enum": ["youtube", "soundcloud", "spotify", "auto"], "default": "youtube"},
                "autoplay": {"type": "boolean", "default": True},
            },
            "required": ["query"],
        },
    ),
    # --- Search & Web Research ---
    ToolSpec(
        name="search_local_files",
        target="windows",
        category="search",
        default_risk=RiskLevel.SAFE,
        description="Search for files on Windows by filename, extension, or text content.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "root": {"type": "string", "description": "Optional starting folder path."},
                "extension": {"type": "string", "description": "Optional extension filter like .pdf or .py."},
                "content_match": {"type": "boolean", "default": False},
                "limit": {"type": "integer", "default": 25},
            },
            "required": ["query"],
        },
    ),
    ToolSpec(
        name="web_search",
        target="ubuntu",
        category="research",
        default_risk=RiskLevel.SAFE,
        description="Search the web from Ubuntu and return top titles, URLs, and snippets.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "max_results": {"type": "integer", "default": 5},
            },
            "required": ["query"],
        },
    ),
    ToolSpec(
        name="fetch_webpage",
        target="ubuntu",
        category="research",
        default_risk=RiskLevel.SAFE,
        description="Fetch and extract clean readable text from a URL for summarization.",
        parameters={
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "max_chars": {"type": "integer", "default": 8000},
            },
            "required": ["url"],
        },
    ),
    # --- Vision & GUI Automation ---
    ToolSpec(
        name="observe_screen",
        target="windows",
        category="vision",
        default_risk=RiskLevel.SAFE,
        description="Capture active window / desktop screenshot, UIA controls, and numbered OCR elements.",
        parameters={
            "type": "object",
            "properties": {
                "include_screenshot": {"type": "boolean", "default": True},
                "include_uia": {"type": "boolean", "default": True},
                "include_ocr_som": {"type": "boolean", "default": True},
                "save_path": {"type": "string", "description": "Optional file path to save the screenshot PNG."},
            },
        },
    ),
    ToolSpec(
        name="mouse_action",
        target="windows",
        category="vision",
        default_risk=RiskLevel.LOW,
        description="Perform mouse click, double click, right click, move, scroll, or drag by coordinates or UI element ID.",
        parameters={
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["click", "double_click", "right_click", "move", "scroll", "drag"],
                },
                "x": {"type": "integer"},
                "y": {"type": "integer"},
                "end_x": {"type": "integer"},
                "end_y": {"type": "integer"},
                "clicks": {"type": "integer", "default": 1},
                "element_id": {"type": "integer", "description": "Numbered element ID returned by observe_screen."},
            },
            "required": ["action"],
        },
    ),
    ToolSpec(
        name="focus_window",
        target="windows",
        category="vision",
        default_risk=RiskLevel.LOW,
        description="Bring a window matching title_query to the foreground.",
        parameters={
            "type": "object",
            "properties": {"title_query": {"type": "string"}},
            "required": ["title_query"],
        },
    ),
    ToolSpec(
        name="list_windows",
        target="windows",
        category="vision",
        default_risk=RiskLevel.SAFE,
        description="List currently visible top-level windows with their titles and positions.",
        parameters={"type": "object", "properties": {}},
    ),
    # --- Browser Automation ---
    ToolSpec(
        name="browser_open",
        target="windows",
        category="browser",
        default_risk=RiskLevel.LOW,
        description="Open a URL in the controlled browser (or default browser).",
        parameters={
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "managed": {"type": "boolean", "default": False, "description": "Use Playwright automation session."},
            },
            "required": ["url"],
        },
    ),
    ToolSpec(
        name="browser_action",
        target="windows",
        category="browser",
        default_risk=RiskLevel.MEDIUM,
        description="Interact with the Playwright-managed browser session (click, fill, extract_text, screenshot, close).",
        parameters={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["click", "fill", "extract_text", "screenshot", "close"]},
                "selector": {"type": "string"},
                "value": {"type": "string"},
            },
            "required": ["action"],
        },
    ),
    # --- Macros ---
    ToolSpec(
        name="save_macro",
        target="ubuntu",
        category="apps",
        default_risk=RiskLevel.LOW,
        description="Save a reusable multi-step automation macro with trigger phrases.",
        parameters={
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "triggers": {"type": "array", "items": {"type": "string"}},
                "steps": {"type": "array", "items": {"type": "object"}},
            },
            "required": ["name", "triggers", "steps"],
        },
    ),
    ToolSpec(
        name="run_macro",
        target="ubuntu",
        category="apps",
        default_risk=RiskLevel.LOW,
        description="Run a previously saved macro by name or trigger phrase.",
        parameters={
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        },
    ),
)

TOOL_REGISTRY: dict[str, ToolSpec] = {spec.name: spec for spec in TOOL_SPECS}


def get_tool_spec(name: str) -> ToolSpec | None:
    """Return ToolSpec by name if registered."""
    return TOOL_REGISTRY.get(name)


def tools_as_ollama_schema(
    names: set[str] | frozenset[str] | None = None,
) -> list[dict[str, Any]]:
    """Format registered tools (optionally filtered by name) in function-calling schema."""
    return [
        {
            "type": "function",
            "function": {
                "name": spec.name,
                "description": spec.description,
                "parameters": spec.parameters,
            },
        }
        for spec in TOOL_SPECS
        if names is None or spec.name in names
    ]


_CATEGORY_HINTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "apps",
        (
            "افتح", "شغل", "اقفل", "اوقف", "وقف", "انهي", "برنامج", "تطبيق", "عملي",
            "ماكرو", "open", "launch", "close", "kill", "stop", "process", "app", "macro",
        ),
    ),
    (
        "browser",
        (
            "يوتيوب", "youtube", "جوجل", "google", "متصفح", "كروم", "chrome", "edge",
            "موقع", "رابط", "صفحة", "browser", "url", "http", "site", "web",
            "اغاني", "أغاني", "اغنية", "أغنية", "موسيقى", "مزيكا", "قران", "قرآن",
            "فيديو", "ساوند", "سوند", "soundcloud", "spotify", "سبوتيفاي", "music", "song", "play",
        ),
    ),
    (
        "files",
        (
            "ملف", "مجلد", "فولدر", "اكتب", "انشئ", "أنشئ", "احذف", "امسح", "انقل",
            "وورد", "اكسل", "file", "folder", "write", "create", "delete", "move",
            "read", "docx", "xlsx", "type",
        ),
    ),
    (
        "system",
        (
            "صوت", "سطوع", "اضاءة", "إضاءة", "واي فاي", "بلوتوث", "بلتوث", "سماعة", "سماعه",
            "حافظة", "كتم", "شاشة", "طاقة", "جهاز", "رام", "volume", "mute", "brightness",
            "wifi", "bluetooth", "speaker", "headphone", "audio", "clipboard", "status",
            "lock", "sleep", "shutdown", "restart", "command", "cmd", "powershell",
        ),
    ),
    (
        "search",
        ("دور", "ابحث", "بحث", "فين", "find", "search", "locate"),
    ),
    (
        "research",
        (
            "ابحث", "بحث", "جوجل", "نت", "انترنت", "إنترنت", "لخص", "ملخص", "مقال",
            "search", "web", "fetch", "summarize", "اخبار", "أخبار", "سعر", "طقس", "اليوم",
        ),
    ),
    (
        "vision",
        ("شاشة", "اضغط", "كليك", "ماوس", "زرار", "نافذة", "سكرين", "screen", "click", "mouse", "window", "hotkey"),
    ),
)

_CORE_TOOLS: frozenset[str] = frozenset(
    {
        "open_app",
        "browser_open",
        "play_media",
        "create_file",
        "web_search",
    }
)


def should_attach_tools(user_text: str) -> bool:
    """Return True if the user prompt likely requires desktop or web tools."""
    low = (user_text or "").lower()
    for _cat, hints in _CATEGORY_HINTS:
        if any(h in low for h in hints):
            return True
    action_cues = (
        "النهاردة", "اليوم", "سعر", "اسعار", "أسعار", "طقس", "حرارة", "خبر", "أخبار",
        "اعمل", "نفذ", "حول", "غير", "وصل", "افصل", "نزل", "حمل", "هات", "وريني",
        "weather", "price", "news", "today", "latest", "switch", "connect", "download",
    )
    return any(cue in low for cue in action_cues)


def tools_for_prompt(user_text: str, max_tools: int = 8) -> list[dict[str, Any]]:
    """Select relevant tools for the prompt to keep local LLM prefill fast."""
    low = (user_text or "").lower()
    matched_categories: set[str] = set()
    for category, hints in _CATEGORY_HINTS:
        if any(h in low for h in hints):
            matched_categories.add(category)

    if not matched_categories:
        selected = set(_CORE_TOOLS) | {"get_system_status", "search_local_files"}
        return tools_as_ollama_schema(selected)

    selected_names: list[str] = []
    for spec in TOOL_SPECS:
        if spec.category in matched_categories and spec.name not in selected_names:
            selected_names.append(spec.name)
            if len(selected_names) >= max_tools:
                break
    for core in ("open_app", "browser_open"):
        if core not in selected_names and len(selected_names) < max_tools:
            selected_names.append(core)
    return tools_as_ollama_schema(set(selected_names))
