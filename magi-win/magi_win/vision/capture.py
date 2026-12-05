"""Screen capture and active window metadata on Windows 11."""

from __future__ import annotations

import base64
import ctypes
import io
import sys
from pathlib import Path
from typing import Any


def get_active_window_info() -> dict[str, Any]:
    """Return title and bounding rectangle of the current foreground window."""
    if sys.platform != "win32":
        return {"title": "", "hwnd": 0, "rect": None}

    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return {"title": "", "hwnd": 0, "rect": None}

    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)

    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", ctypes.c_long),
            ("top", ctypes.c_long),
            ("right", ctypes.c_long),
            ("bottom", ctypes.c_long),
        ]

    rect = RECT()
    rect_dict = None
    if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        rect_dict = {
            "left": rect.left,
            "top": rect.top,
            "right": rect.right,
            "bottom": rect.bottom,
        }
    return {"title": buf.value, "hwnd": int(hwnd), "rect": rect_dict}


def list_visible_windows(limit: int = 30) -> list[dict[str, Any]]:
    """Enumerate visible top-level desktop windows with non-empty titles."""
    if sys.platform != "win32":
        return []

    user32 = ctypes.windll.user32
    windows: list[dict[str, Any]] = []

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if title:
            windows.append({"hwnd": int(hwnd), "title": title})
        return len(windows) < limit

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return windows


def focus_window_by_title(title_query: str) -> dict[str, Any]:
    """Find a visible window matching title_query and bring it to foreground."""
    if sys.platform != "win32":
        return {"ok": False, "error": "focus_window is only supported on Windows."}

    query = (title_query or "").strip().lower()
    if not query:
        return {"ok": False, "error": "Empty title_query."}

    matches = [w for w in list_visible_windows(80) if query in w["title"].lower()]
    if not matches:
        return {"ok": False, "error": f"No visible window matching '{title_query}'."}

    user32 = ctypes.windll.user32
    hwnd = matches[0]["hwnd"]
    sw_restore = 9
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, sw_restore)
    user32.SetForegroundWindow(hwnd)
    return {"ok": True, "window": matches[0], "message": f"Focused '{matches[0]['title']}'"}


def capture_screen(save_path: str | None = None) -> dict[str, Any]:
    """Capture the primary desktop monitor using mss and return PNG base64 + size."""
    try:
        import mss
        from PIL import Image
    except ImportError as exc:
        return {"ok": False, "error": f"Missing screen capture dependency: {exc}"}

    with mss.mss() as sct:
        monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
        shot = sct.grab(monitor)
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    png_bytes = buf.getvalue()

    saved_to = None
    if save_path:
        dest = Path(save_path).expanduser()
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(png_bytes)
        saved_to = str(dest)

    return {
        "ok": True,
        "width": img.width,
        "height": img.height,
        "offset_x": monitor["left"],
        "offset_y": monitor["top"],
        "png_bytes": png_bytes,
        "screenshot_base64": base64.b64encode(png_bytes).decode("ascii"),
        "saved_to": saved_to,
    }
