"""UI package exports."""

from magi_win.ui.dashboard import MagiDashboardWindow
from magi_win.ui.overlay import MagiOverlayWindow
from magi_win.ui.tray import MagiTrayManager

__all__ = ["MagiOverlayWindow", "MagiDashboardWindow", "MagiTrayManager"]
