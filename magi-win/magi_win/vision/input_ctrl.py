"""Win32 SendInput mouse and keyboard controller with Unicode Arabic support."""

from __future__ import annotations

import ctypes
import sys
import time
from typing import Any, Iterable

from magi_win.security.kill_switch import KillSwitch

_INPUT_MOUSE = 0
_INPUT_KEYBOARD = 1

_MOUSEEVENTF_MOVE = 0x0001
_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_RIGHTDOWN = 0x0008
_MOUSEEVENTF_RIGHTUP = 0x0010
_MOUSEEVENTF_WHEEL = 0x0800
_MOUSEEVENTF_ABSOLUTE = 0x8000

_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004

_VK_MAP: dict[str, int] = {
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "shift": 0x10,
    "win": 0x5B,
    "windows": 0x5B,
    "enter": 0x0D,
    "return": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "del": 0x2E,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "home": 0x24,
    "end": 0x23,
    "pgup": 0x21,
    "pgdn": 0x22,
    "f1": 0x70,
    "f2": 0x71,
    "f3": 0x72,
    "f4": 0x73,
    "f5": 0x74,
    "f11": 0x7A,
    "f12": 0x7B,
}


def _vk_from_name(key: str) -> int:
    clean = key.strip().lower()
    if clean in _VK_MAP:
        return _VK_MAP[clean]
    if len(clean) == 1:
        ch = clean.upper()
        if "A" <= ch <= "Z" or "0" <= ch <= "9":
            return ord(ch)
    raise ValueError(f"Unsupported hotkey token: '{key}'")


if sys.platform == "win32":
    ULONG_PTR = ctypes.POINTER(ctypes.c_ulong)

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", ctypes.c_long),
            ("dy", ctypes.c_long),
            ("mouseData", ctypes.c_ulong),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", ctypes.c_ushort),
            ("wScan", ctypes.c_ushort),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", ctypes.c_ulong), ("union", _INPUT_UNION)]


def _send_inputs(inputs: list[Any]) -> None:
    arr = (_INPUT * len(inputs))(*inputs)
    ctypes.windll.user32.SendInput(len(inputs), arr, ctypes.sizeof(_INPUT))


def send_unicode_text(text: str, kill_switch: KillSwitch | None = None) -> None:
    """Type arbitrary Unicode text (including Arabic) directly via KEYEVENTF_UNICODE."""
    if sys.platform != "win32":
        raise RuntimeError("Unicode keyboard input is only supported on Windows.")
    for ch in text:
        if kill_switch:
            kill_switch.check_or_raise()
        if ch == "\n":
            send_hotkey(["enter"])
            continue
        code = ord(ch)
        down = _INPUT(
            type=_INPUT_KEYBOARD,
            union=_INPUT_UNION(
                ki=_KEYBDINPUT(wVk=0, wScan=code, dwFlags=_KEYEVENTF_UNICODE, time=0)
            ),
        )
        up = _INPUT(
            type=_INPUT_KEYBOARD,
            union=_INPUT_UNION(
                ki=_KEYBDINPUT(
                    wVk=0,
                    wScan=code,
                    dwFlags=_KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP,
                    time=0,
                )
            ),
        )
        _send_inputs([down, up])


def send_hotkey(keys: Iterable[str]) -> None:
    """Press and release a key chord such as ['ctrl', 's'] or ['alt', 'tab']."""
    if sys.platform != "win32":
        raise RuntimeError("Hotkeys are only supported on Windows.")
    vks = [_vk_from_name(k) for k in keys]
    downs = [
        _INPUT(
            type=_INPUT_KEYBOARD,
            union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=vk, wScan=0, dwFlags=0, time=0)),
        )
        for vk in vks
    ]
    ups = [
        _INPUT(
            type=_INPUT_KEYBOARD,
            union=_INPUT_UNION(
                ki=_KEYBDINPUT(wVk=vk, wScan=0, dwFlags=_KEYEVENTF_KEYUP, time=0)
            ),
        )
        for vk in reversed(vks)
    ]
    _send_inputs(downs + ups)


def perform_mouse_action(
    *,
    action: str,
    x: int | None = None,
    y: int | None = None,
    end_x: int | None = None,
    end_y: int | None = None,
    clicks: int = 1,
    kill_switch: KillSwitch | None = None,
) -> dict[str, str | int | bool]:
    """Perform a Win32 mouse action at screen pixel coordinates."""
    if sys.platform != "win32":
        return {"ok": False, "error": "Mouse control is only supported on Windows."}
    if kill_switch:
        kill_switch.check_or_raise()

    user32 = ctypes.windll.user32
    if x is not None and y is not None:
        user32.SetCursorPos(int(x), int(y))
        time.sleep(0.03)

    if action == "move":
        return {"ok": True, "message": f"Moved cursor to ({x}, {y})."}

    if action == "scroll":
        delta = int(clicks) * 120
        inp = _INPUT(
            type=_INPUT_MOUSE,
            union=_INPUT_UNION(
                mi=_MOUSEINPUT(dx=0, dy=0, mouseData=delta & 0xFFFFFFFF, dwFlags=_MOUSEEVENTF_WHEEL)
            ),
        )
        _send_inputs([inp])
        return {"ok": True, "message": f"Scrolled {clicks} notches."}

    if action == "right_click":
        _send_inputs(
            [
                _INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dwFlags=_MOUSEEVENTF_RIGHTDOWN))),
                _INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dwFlags=_MOUSEEVENTF_RIGHTUP))),
            ]
        )
        return {"ok": True, "message": f"Right-clicked at ({x}, {y})."}

    if action in {"click", "double_click"}:
        count = 2 if action == "double_click" else max(1, int(clicks))
        for _ in range(count):
            if kill_switch:
                kill_switch.check_or_raise()
            _send_inputs(
                [
                    _INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dwFlags=_MOUSEEVENTF_LEFTDOWN))),
                    _INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dwFlags=_MOUSEEVENTF_LEFTUP))),
                ]
            )
            time.sleep(0.05)
        return {"ok": True, "message": f"Performed {action} at ({x}, {y})."}

    if action == "drag":
        if end_x is None or end_y is None:
            return {"ok": False, "error": "drag requires end_x and end_y."}
        _send_inputs([_INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dwFlags=_MOUSEEVENTF_LEFTDOWN)))])
        time.sleep(0.05)
        user32.SetCursorPos(int(end_x), int(end_y))
        time.sleep(0.05)
        _send_inputs([_INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dwFlags=_MOUSEEVENTF_LEFTUP)))])
        return {"ok": True, "message": f"Dragged from ({x}, {y}) to ({end_x}, {end_y})."}

    return {"ok": False, "error": f"Unknown mouse action '{action}'."}
