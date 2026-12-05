"""Set-of-Mark (SoM) screen element observer combining UIA + optional RapidOCR."""

from __future__ import annotations

import io
from typing import Any

from magi_win.vision.capture import capture_screen, get_active_window_info
from magi_win.vision.uia_tree import extract_uia_controls


class ScreenObserver:
    """Maintains latest observed UI elements so mouse_action(element_id=...) stays exact."""

    def __init__(self) -> None:
        self.last_elements: dict[int, dict[str, Any]] = {}
        self._ocr_engine: Any = None
        self._ocr_checked = False

    def _get_ocr(self) -> Any:
        if self._ocr_checked:
            return self._ocr_engine
        self._ocr_checked = True
        try:
            from rapidocr_onnxruntime import RapidOCR

            self._ocr_engine = RapidOCR()
        except Exception:
            self._ocr_engine = None
        return self._ocr_engine

    def resolve_element(self, element_id: int) -> tuple[int, int] | None:
        el = self.last_elements.get(element_id)
        if not el:
            return None
        return int(el["x"]), int(el["y"])

    def observe(
        self,
        *,
        include_screenshot: bool = True,
        include_uia: bool = True,
        include_ocr_som: bool = True,
        save_path: str | None = None,
    ) -> dict[str, Any]:
        active = get_active_window_info()
        elements: list[dict[str, Any]] = []

        if include_uia:
            elements.extend(extract_uia_controls())

        shot: dict[str, Any] = {}
        if include_screenshot or include_ocr_som or save_path:
            shot = capture_screen(save_path=save_path)
            if not shot.get("ok"):
                return shot

        if include_ocr_som and shot.get("png_bytes"):
            ocr = self._get_ocr()
            if ocr is not None:
                elements.extend(
                    self._extract_ocr_elements(
                        shot["png_bytes"],
                        offset_x=int(shot.get("offset_x", 0)),
                        offset_y=int(shot.get("offset_y", 0)),
                    )
                )

        # Deduplicate near-identical centers and assign 1-based SoM IDs
        deduped = self._deduplicate_elements(elements)[:60]
        self.last_elements.clear()
        numbered: list[dict[str, Any]] = []
        for idx, item in enumerate(deduped, 1):
            entry = {**item, "id": idx}
            self.last_elements[idx] = entry
            numbered.append(entry)

        result: dict[str, Any] = {
            "ok": True,
            "active_window": active,
            "elements": numbered,
            "message": f"تم رصد الشاشة ({len(numbered)} عنصر تفاعلي).",
        }
        if shot:
            result["width"] = shot["width"]
            result["height"] = shot["height"]
            if shot.get("saved_to"):
                result["saved_to"] = shot["saved_to"]
            if include_screenshot:
                result["screenshot_base64"] = shot["screenshot_base64"]
        return result

    def _extract_ocr_elements(
        self, png_bytes: bytes, *, offset_x: int, offset_y: int
    ) -> list[dict[str, Any]]:
        import numpy as np
        from PIL import Image

        img = np.array(Image.open(io.BytesIO(png_bytes)))
        ocr_out, _ = self._ocr_engine(img)
        if not ocr_out:
            return []
        found: list[dict[str, Any]] = []
        for box, text, conf in ocr_out:
            clean = str(text or "").strip()
            if not clean or float(conf or 0) < 0.5:
                continue
            xs = [pt[0] for pt in box]
            ys = [pt[1] for pt in box]
            cx = int(sum(xs) / 4) + offset_x
            cy = int(sum(ys) / 4) + offset_y
            found.append(
                {
                    "label": clean[:80],
                    "type": "Text",
                    "source": "ocr",
                    "x": cx,
                    "y": cy,
                    "rect": [
                        int(min(xs)) + offset_x,
                        int(min(ys)) + offset_y,
                        int(max(xs)) + offset_x,
                        int(max(ys)) + offset_y,
                    ],
                }
            )
        return found

    @staticmethod
    def _deduplicate_elements(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
        kept: list[dict[str, Any]] = []
        for item in elements:
            cx, cy = int(item["x"]), int(item["y"])
            if any(
                abs(cx - int(prev["x"])) < 14 and abs(cy - int(prev["y"])) < 14
                for prev in kept
            ):
                continue
            kept.append(item)
        return kept
