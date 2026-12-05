"""Windows screen capture, UIA inspection, Set-of-Mark, and input control."""

from magi_win.vision.capture import (
    capture_screen,
    focus_window_by_title,
    get_active_window_info,
    list_visible_windows,
)
from magi_win.vision.input_ctrl import (
    perform_mouse_action,
    send_hotkey,
    send_unicode_text,
)
from magi_win.vision.som_ocr import ScreenObserver

__all__ = [
    "capture_screen",
    "focus_window_by_title",
    "get_active_window_info",
    "list_visible_windows",
    "perform_mouse_action",
    "send_hotkey",
    "send_unicode_text",
    "ScreenObserver",
]
