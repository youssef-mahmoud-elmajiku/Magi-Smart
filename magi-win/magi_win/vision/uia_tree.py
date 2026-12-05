"""Windows UI Automation (UIA) tree extractor for exact zero-LLM element coordinates."""

from __future__ import annotations

import sys
from typing import Any

_INTERACTIVE_CONTROL_TYPES = frozenset(
    {
        "ButtonControl",
        "EditControl",
        "MenuItemControl",
        "CheckBoxControl",
        "RadioButtonControl",
        "ComboBoxControl",
        "TabItemControl",
        "HyperlinkControl",
        "ListItemControl",
        "TreeItemControl",
    }
)


def extract_uia_controls(max_elements: int = 45) -> list[dict[str, Any]]:
    """Inspect the active foreground window using Windows UIA and return interactive bounds."""
    if sys.platform != "win32":
        return []
    try:
        import uiautomation as auto
    except ImportError:
        return []

    elements: list[dict[str, Any]] = []
    try:
        fg = auto.GetForegroundControl()
        if fg is None:
            return []

        queue: list[tuple[Any, int]] = [(fg, 0)]
        while queue and len(elements) < max_elements:
            ctrl, depth = queue.pop(0)
            if depth > 6:
                continue
            try:
                ctype = ctrl.ControlTypeName or ""
                name = (ctrl.Name or "").strip()
                rect = ctrl.BoundingRectangle
                if (
                    ctype in _INTERACTIVE_CONTROL_TYPES
                    and name
                    and rect
                    and rect.width() > 4
                    and rect.height() > 4
                ):
                    elements.append(
                        {
                            "label": name[:80],
                            "type": ctype.replace("Control", ""),
                            "source": "uia",
                            "x": int((rect.left + rect.right) / 2),
                            "y": int((rect.top + rect.bottom) / 2),
                            "rect": [rect.left, rect.top, rect.right, rect.bottom],
                        }
                    )
                for child in ctrl.GetChildren():
                    queue.append((child, depth + 1))
            except Exception:
                continue
    except Exception:
        return elements
    return elements
