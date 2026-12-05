"""Emergency kill switch (Escape x3 and top-left corner failsafe) for GUI automation."""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from collections.abc import Callable


class KillSwitch:
    """Monitors emergency abort triggers during automated mouse/keyboard control."""

    def __init__(self, on_trigger: Callable[[], None] | None = None) -> None:
        self._aborted = threading.Event()
        self._stop_monitor = threading.Event()
        self._thread: threading.Thread | None = None
        self._on_trigger = on_trigger

    def is_aborted(self) -> bool:
        return self._aborted.is_set()

    def trigger(self) -> None:
        was_set = self._aborted.is_set()
        self._aborted.set()
        if not was_set and self._on_trigger:
            try:
                self._on_trigger()
            except Exception:
                pass

    def reset(self) -> None:
        self._aborted.clear()

    def check_or_raise(self) -> None:
        if self._aborted.is_set():
            raise RuntimeError("Emergency kill switch triggered; action halted.")

    def start_monitoring(self) -> None:
        if sys.platform != "win32" or (self._thread and self._thread.is_alive()):
            return
        self._stop_monitor.clear()
        self._thread = threading.Thread(
            target=self._monitor_loop, name="MagiKillSwitch", daemon=True
        )
        self._thread.start()

    def stop_monitoring(self) -> None:
        self._stop_monitor.set()

    def _monitor_loop(self) -> None:
        user32 = ctypes.windll.user32
        vk_escape = 0x1B
        esc_times: list[float] = []
        prev_down = False

        class POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        pt = POINT()
        while not self._stop_monitor.is_set():
            now = time.monotonic()
            state = user32.GetAsyncKeyState(vk_escape)
            is_down = bool(state & 0x8000)
            if is_down and not prev_down:
                esc_times = [t for t in esc_times if now - t < 1.2]
                esc_times.append(now)
                if len(esc_times) >= 3:
                    self.trigger()
                    esc_times.clear()
            prev_down = is_down

            # Top-left corner failsafe only triggers if user slams cursor into (0..2, 0..2)
            # during an active abortable run when enabled by caller.
            if user32.GetCursorPos(ctypes.byref(pt)):
                if pt.x == 0 and pt.y == 0:
                    # Require staying at exact (0, 0) briefly to avoid false triggers
                    time.sleep(0.15)
                    if user32.GetCursorPos(ctypes.byref(pt)) and pt.x == 0 and pt.y == 0:
                        self.trigger()
            time.sleep(0.05)
