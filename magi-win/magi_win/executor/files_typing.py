"""File CRUD, Office document creation, and Unicode/Arabic typing on Windows."""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

from magi_win.executor.system_ctrl import clipboard_action
from magi_win.security.kill_switch import KillSwitch
from magi_win.vision.capture import focus_window_by_title
from magi_win.vision.input_ctrl import send_hotkey, send_unicode_text

_FOLDER_SHORTCUTS: dict[str, str] = {
    "desktop": "Desktop",
    "الديسكتوب": "Desktop",
    "سطح المكتب": "Desktop",
    "documents": "Documents",
    "المستندات": "Documents",
    "downloads": "Downloads",
    "التنزيلات": "Downloads",
}


def resolve_user_path(raw_path: str) -> Path:
    """Expand ~ and Arabic/English standard folder shortcuts into an absolute Path."""
    clean = (raw_path or "~").strip().strip('"').strip("'")
    parts = clean.replace("\\", "/").split("/")
    if parts and parts[0].lower() in _FOLDER_SHORTCUTS:
        parts[0] = str(Path.home() / _FOLDER_SHORTCUTS[parts[0].lower()])
        clean = "/".join(parts)
    return Path(clean).expanduser().resolve()


def create_file(
    path: str, content: str = "", overwrite: bool = False
) -> dict[str, Any]:
    target = resolve_user_path(path)
    if target.exists() and not overwrite:
        return {"ok": False, "error": f"الملف موجود بالفعل: {target}"}
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content or "", encoding="utf-8")
    return {"ok": True, "path": str(target), "message": f"تم إنشاء الملف: {target}"}


def read_file(path: str, max_chars: int = 8000) -> dict[str, Any]:
    target = resolve_user_path(path)
    if not target.exists() or not target.is_file():
        return {"ok": False, "error": f"الملف غير موجود: {target}"}
    text = target.read_text(encoding="utf-8", errors="replace")
    truncated = len(text) > max_chars
    return {
        "ok": True,
        "path": str(target),
        "content": text[:max_chars],
        "truncated": truncated,
    }


def create_folder(path: str) -> dict[str, Any]:
    target = resolve_user_path(path)
    target.mkdir(parents=True, exist_ok=True)
    return {"ok": True, "path": str(target), "message": f"تم إنشاء المجلد: {target}"}


def move_or_rename(src: str, dst: str) -> dict[str, Any]:
    src_path = resolve_user_path(src)
    dst_path = resolve_user_path(dst)
    if not src_path.exists():
        return {"ok": False, "error": f"المسار غير موجود: {src_path}"}
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    moved = shutil.move(str(src_path), str(dst_path))
    return {"ok": True, "path": moved, "message": f"تم النقل إلى: {moved}"}


def delete_path(path: str, to_recycle_bin: bool = True) -> dict[str, Any]:
    target = resolve_user_path(path)
    if not target.exists():
        return {"ok": False, "error": f"المسار غير موجود: {target}"}
    if to_recycle_bin:
        try:
            from send2trash import send2trash

            send2trash(str(target))
            return {
                "ok": True,
                "message": f"تم نقل '{target.name}' إلى سلة المحذوفات.",
            }
        except ImportError:
            pass
    if target.is_dir():
        shutil.rmtree(target)
    else:
        target.unlink()
    return {"ok": True, "message": f"تم حذف '{target}' نهائياً."}


def list_directory(path: str = "~", pattern: str | None = None) -> dict[str, Any]:
    target = resolve_user_path(path)
    if not target.exists() or not target.is_dir():
        return {"ok": False, "error": f"المجلد غير موجود: {target}"}
    entries = list(target.glob(pattern) if pattern else target.iterdir())
    entries.sort(key=lambda p: (not p.is_dir(), p.name.lower()))
    items = [
        {
            "name": p.name,
            "type": "dir" if p.is_dir() else "file",
            "size": p.stat().st_size if p.is_file() else 0,
        }
        for p in entries[:100]
    ]
    return {"ok": True, "path": str(target), "items": items}


def create_office_doc(
    path: str,
    doc_type: str,
    title: str = "",
    body: str = "",
    rows: list[list[str]] | None = None,
) -> dict[str, Any]:
    target = resolve_user_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    if doc_type == "docx":
        try:
            from docx import Document
        except ImportError:
            return {"ok": False, "error": "python-docx is not installed."}
        doc = Document()
        if title:
            doc.add_heading(title, level=1)
        for para in (body or "").splitlines():
            doc.add_paragraph(para)
        doc.save(str(target))
        return {"ok": True, "path": str(target), "message": f"تم إنشاء مستند Word: {target}"}

    if doc_type == "xlsx":
        try:
            from openpyxl import Workbook
        except ImportError:
            return {"ok": False, "error": "openpyxl is not installed."}
        wb = Workbook()
        ws = wb.active
        if title:
            ws.title = title[:31]
        for row in rows or []:
            ws.append(list(row))
        wb.save(str(target))
        return {"ok": True, "path": str(target), "message": f"تم إنشاء ملف Excel: {target}"}

    return {"ok": False, "error": f"Unsupported doc_type '{doc_type}'."}


def type_text(
    text: str,
    window_title: str | None = None,
    press_enter: bool = False,
    kill_switch: KillSwitch | None = None,
) -> dict[str, Any]:
    """Type Arabic or English text cleanly into the foreground or specified window."""
    if window_title:
        focus_res = focus_window_by_title(window_title)
        if not focus_res.get("ok"):
            return focus_res
        time.sleep(0.15)

    # For very long text, temporarily paste via clipboard then restore prior clipboard content
    if len(text) > 250:
        prev = clipboard_action("get")
        clipboard_action("set", text)
        send_hotkey(["ctrl", "v"])
        time.sleep(0.08)
        if prev.get("ok") and isinstance(prev.get("text"), str):
            clipboard_action("set", prev["text"])
    else:
        send_unicode_text(text, kill_switch=kill_switch)

    if press_enter:
        send_hotkey(["enter"])
    return {"ok": True, "message": "تمت الكتابة بنجاح."}
