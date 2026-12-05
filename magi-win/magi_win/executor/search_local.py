"""Fast local file and text content search on Windows."""

from __future__ import annotations

import os
from collections import deque
from pathlib import Path
from typing import Any

from magi_win.executor.files_typing import resolve_user_path

_SKIP_DIRS = frozenset(
    {
        ".git",
        "node_modules",
        "__pycache__",
        ".venv",
        "venv",
        "$recycle.bin",
        "system volume information",
        "appdata",
    }
)


def search_local_files(
    query: str,
    root: str | None = None,
    extension: str | None = None,
    content_match: bool = False,
    limit: int = 25,
) -> dict[str, Any]:
    """Breadth-first search across user folders for filenames or UTF-8 text content."""
    q = (query or "").strip().lower()
    if not q:
        return {"ok": False, "error": "Empty search query."}

    ext = (extension or "").strip().lower()
    if ext and not ext.startswith("."):
        ext = f".{ext}"

    roots = (
        [resolve_user_path(root)]
        if root
        else [
            Path.home() / "Desktop",
            Path.home() / "Documents",
            Path.home() / "Downloads",
            Path("E:/") if Path("E:/").exists() else Path.home(),
        ]
    )

    matches: list[str] = []
    queue: deque[tuple[Path, int]] = deque((r, 0) for r in roots if r.exists())
    seen_dirs: set[str] = set()

    while queue and len(matches) < limit:
        current, depth = queue.popleft()
        key = str(current).lower()
        if key in seen_dirs or depth > 6:
            continue
        seen_dirs.add(key)

        try:
            with os.scandir(current) as it:
                for entry in it:
                    name_low = entry.name.lower()
                    if entry.is_dir(follow_symlinks=False):
                        if name_low not in _SKIP_DIRS and not name_low.startswith("."):
                            queue.append((Path(entry.path), depth + 1))
                        continue

                    if ext and not name_low.endswith(ext):
                        continue

                    if q in name_low:
                        matches.append(entry.path)
                    elif content_match:
                        try:
                            stat = entry.stat()
                            if stat.st_size <= 1_000_000:
                                text = Path(entry.path).read_text(
                                    encoding="utf-8", errors="ignore"
                                )
                                if q in text.lower():
                                    matches.append(entry.path)
                        except OSError:
                            pass

                    if len(matches) >= limit:
                        break
        except (PermissionError, OSError):
            continue

    return {"ok": True, "query": query, "matches": matches}
