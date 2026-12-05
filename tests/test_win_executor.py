"""Tests for WindowsExecutor file operations, search, Office docs, commands, and vision checks."""

from __future__ import annotations

from pathlib import Path

import pytest

from magi_shared.safety import SafetyPolicy
from magi_win.executor.dispatcher import WindowsExecutor
from magi_win.security.gate import SafetyGate
from magi_win.security.kill_switch import KillSwitch


@pytest.mark.asyncio
async def test_executor_files_search_and_office(tmp_path: Path) -> None:
    exe = WindowsExecutor(SafetyGate(SafetyPolicy(), KillSwitch()))

    folder = tmp_path / "notes"
    res_dir = await exe.execute("create_folder", {"path": str(folder)})
    assert res_dir["ok"] is True and folder.is_dir()

    file_path = folder / "hello_ar.txt"
    res_file = await exe.execute(
        "create_file", {"path": str(file_path), "content": "مرحباً ماجي"}
    )
    assert res_file["ok"] is True

    res_read = await exe.execute("read_file", {"path": str(file_path)})
    assert res_read["ok"] is True
    assert "مرحباً ماجي" in res_read["content"]

    res_list = await exe.execute("list_directory", {"path": str(folder)})
    assert res_list["ok"] is True
    assert any(item["name"] == "hello_ar.txt" for item in res_list["items"])

    res_search = await exe.execute(
        "search_local_files",
        {"query": "ماجي", "root": str(tmp_path), "content_match": True},
    )
    assert res_search["ok"] is True
    assert str(file_path.resolve()) in [str(Path(p).resolve()) for p in res_search["matches"]]

    xlsx_path = tmp_path / "report.xlsx"
    res_xl = await exe.execute(
        "create_office_doc",
        {
            "path": str(xlsx_path),
            "doc_type": "xlsx",
            "title": "Sales",
            "rows": [["Item", "Price"], ["Laptop", "1000"]],
        },
    )
    assert res_xl["ok"] is True and xlsx_path.exists()

    # Delete permanently inside tmp_path with confirmation
    res_del = await exe.execute(
        "delete_path",
        {"path": str(file_path), "to_recycle_bin": False},
        already_confirmed=True,
    )
    assert res_del["ok"] is True and not file_path.exists()


@pytest.mark.asyncio
async def test_executor_process_status_commands_and_element_guard() -> None:
    exe = WindowsExecutor(SafetyGate(SafetyPolicy(), KillSwitch()))

    procs = await exe.execute("list_processes", {"top_n": 5})
    assert procs["ok"] is True and len(procs["processes"]) <= 5

    status = await exe.execute("get_system_status", {})
    assert status["ok"] is True and status["ram_total_gb"] > 0

    ro = await exe.execute("run_command", {"command": "echo magi_ok", "shell": "cmd"})
    assert ro["ok"] is True and "magi_ok" in ro["stdout"]

    blocked = await exe.execute(
        "run_command", {"command": "rm -rf /"}, already_confirmed=True
    )
    assert blocked["ok"] is False and blocked["blocked"] is True

    bad_mouse = await exe.execute(
        "mouse_action", {"action": "click", "element_id": 999}
    )
    assert bad_mouse["ok"] is False


def test_app_alias_arabic_normalization() -> None:
    from magi_win.executor.apps_procs import _resolve_alias

    assert _resolve_alias("برنامج الإكسيل") == "excel"
    assert _resolve_alias("تطبيق الوورد") == "winword"
    assert _resolve_alias("اكسل") == "excel"
    assert _resolve_alias("الـ Task Manager") == "taskmgr"
    assert _resolve_alias("ال Taskbar") == "ms-settings:taskbar"
    assert _resolve_alias("التاسك مانجر") == "taskmgr"
