"""Application launching, process management, and command execution on Windows."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import psutil

from magi_shared.safety import CRITICAL_PROCESS_NAMES, is_command_blocked

_AR_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670]")


def _norm_app_key(text: str) -> str:
    clean = (text or "").strip(" \t\r\n\"'.,،؟!?;؛:")
    clean = _AR_DIACRITICS_RE.sub("", clean)
    clean = clean.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    clean = clean.replace("ى", "ي").replace("ة", "ه")
    return re.sub(r"\s+", " ", clean).lower()


APP_ALIASES: dict[str, str] = {
    "chrome": "chrome",
    "google chrome": "chrome",
    "كروم": "chrome",
    "جوجل كروم": "chrome",
    "قوقل كروم": "chrome",
    "edge": "msedge",
    "msedge": "msedge",
    "ايدج": "msedge",
    "ادج": "msedge",
    "firefox": "firefox",
    "فايرفوكس": "firefox",
    "notepad": "notepad",
    "المفكرة": "notepad",
    "المفكره": "notepad",
    "نوتباد": "notepad",
    "calc": "calc",
    "calculator": "calc",
    "الحاسبة": "calc",
    "الحاسبه": "calc",
    "الالة الحاسبة": "calc",
    "الاله الحاسبه": "calc",
    "paint": "mspaint",
    "mspaint": "mspaint",
    "الرسام": "mspaint",
    "explorer": "explorer",
    "file explorer": "explorer",
    "مدير الملفات": "explorer",
    "مستكشف الملفات": "explorer",
    "الملفات": "explorer",
    "cmd": "cmd",
    "terminal": "wt",
    "تيرمينال": "wt",
    "powershell": "powershell",
    "باورشيل": "powershell",
    "vscode": "code",
    "vs code": "code",
    "code": "code",
    "في اس كود": "code",
    "word": "winword",
    "winword": "winword",
    "وورد": "winword",
    "الوورد": "winword",
    "الورد": "winword",
    "برنامج وورد": "winword",
    "برنامج الوورد": "winword",
    "مايكروسوفت وورد": "winword",
    "excel": "excel",
    "microsoft excel": "excel",
    "office excel": "excel",
    "اكسل": "excel",
    "الاكسل": "excel",
    "اكسيل": "excel",
    "الاكسيل": "excel",
    "ايكسل": "excel",
    "اكسال": "excel",
    "برنامج اكسل": "excel",
    "برنامج الاكسل": "excel",
    "برنامج اكسيل": "excel",
    "برنامج الاكسيل": "excel",
    "مايكروسوفت اكسل": "excel",
    "مايكروسوفت اكسيل": "excel",
    "powerpoint": "powerpnt",
    "باوربوينت": "powerpnt",
    "بوربوينت": "powerpnt",
    "البوربوينت": "powerpnt",
    "برنامج باوربوينت": "powerpnt",
    "task manager": "taskmgr",
    "taskmgr": "taskmgr",
    "مدير المهام": "taskmgr",
    "اداره المهام": "taskmgr",
    "تاسك مانجر": "taskmgr",
    "التاسك مانجر": "taskmgr",
    "taskbar": "ms-settings:taskbar",
    "تاسك بار": "ms-settings:taskbar",
    "التاسك بار": "ms-settings:taskbar",
    "شريط المهام": "ms-settings:taskbar",
    "اعدادات شريط المهام": "ms-settings:taskbar",
    "settings": "ms-settings:",
    "الاعدادات": "ms-settings:",
    "اعدادات": "ms-settings:",
    "control panel": "control",
    "لوحة التحكم": "control",
    "لوحه التحكم": "control",
    "كونترول بانل": "control",
    "device manager": "devmgmt.msc",
    "اداره الاجهزه": "devmgmt.msc",
    "ديفايس مانجر": "devmgmt.msc",
    "services": "services.msc",
    "الخدمات": "services.msc",
    "snipping tool": "snippingtool",
    "اداه القص": "snippingtool",
    "resource monitor": "resmon",
    "registry": "regedit",
    "regedit": "regedit",
    "discord": "discord",
    "ديسكورد": "discord",
    "telegram": "telegram",
    "تيليجرام": "telegram",
    "تليجرام": "telegram",
    "spotify": "spotify",
    "سبوتيفاي": "spotify",
    "vlc": "vlc",
    "obs": "obs64",
    "photoshop": "photoshop",
    "فوتوشوب": "photoshop",
}

_ELEVATED_OR_SHELL_TOOLS = frozenset(
    {"taskmgr", "taskmgr.exe", "regedit", "regedit.exe", "resmon", "perfmon", "msconfig"}
)


def _resolve_alias(clean: str) -> str:
    key = _norm_app_key(clean)
    if key in APP_ALIASES:
        return APP_ALIASES[key]
    stripped_prefix = re.sub(r"^(?:برنامج|تطبيق|app|program)\s+", "", key).strip()
    stripped_prefix = re.sub(r"^الـ?\s+(?=[a-z])", "", stripped_prefix).strip()
    if stripped_prefix in APP_ALIASES:
        return APP_ALIASES[stripped_prefix]
    if key != stripped_prefix:
        return stripped_prefix
    return APP_ALIASES.get(clean.lower(), clean)


def _launch_win_exe(exe_path: str | Path, args: list[str] | None = None) -> None:
    """Launch a Windows executable, falling back to ShellExecuteW for UAC-elevated apps like Task Manager."""
    target = str(exe_path)
    base_name = Path(target).name.lower()
    if sys.platform == "win32" and (base_name in _ELEVATED_OR_SHELL_TOOLS or base_name.endswith(".msc")):
        if args:
            os.startfile(target, "open")  # type: ignore[attr-defined]
        else:
            os.startfile(target)  # type: ignore[attr-defined]
        return
    try:
        subprocess.Popen([target, *(args or [])], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        if sys.platform == "win32":
            os.startfile(target)  # type: ignore[attr-defined]
        else:
            raise


def _lookup_windows_app_path(exe_name: str) -> Path | None:
    if sys.platform != "win32":
        return None
    try:
        import winreg

        base = exe_name if exe_name.lower().endswith(".exe") else f"{exe_name}.exe"
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(
                    hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{base}"
                ) as key:
                    val, _ = winreg.QueryValueEx(key, "")
                    cand = Path(str(val).strip().strip('"'))
                    if cand.exists():
                        return cand
            except OSError:
                continue
    except Exception:
        pass
    return None


def _index_start_menu_apps() -> dict[str, Path]:
    """Scan Windows Start Menu directories for .lnk application shortcuts."""
    dirs = [
        Path(os.environ.get("ProgramData", r"C:\ProgramData"))
        / "Microsoft/Windows/Start Menu/Programs",
        Path(os.environ.get("APPDATA", ""))
        / "Microsoft/Windows/Start Menu/Programs",
    ]
    found: dict[str, Path] = {}
    for root in dirs:
        if not root.exists():
            continue
        for lnk in root.rglob("*.lnk"):
            found[lnk.stem.lower()] = lnk
    return found


def open_app(query: str, args: list[str] | None = None) -> dict[str, Any]:
    """Launch an application by alias, executable name, URI, Registry App Path, or Start Menu shortcut."""
    clean = (query or "").strip(" \t\r\n\"'.,،؟!?;؛:")
    if not clean:
        return {"ok": False, "error": "Empty application name."}

    normalized = _resolve_alias(clean)
    if normalized.endswith(":"):
        if sys.platform == "win32":
            os.startfile(normalized)  # type: ignore[attr-defined]
            return {"ok": True, "message": f"تم فتح {clean}"}
        return {"ok": False, "error": "URI launching requires Windows."}

    exe = shutil.which(normalized)
    if exe:
        _launch_win_exe(exe, args)
        return {"ok": True, "path": exe, "message": f"تم تشغيل {clean}"}

    if sys.platform == "win32":
        # Direct lookup in Windows Registry App Paths (handles Office, Chrome, etc. cleanly without shell dialogs)
        reg_path = _lookup_windows_app_path(normalized)
        if reg_path:
            _launch_win_exe(reg_path, args)
            return {"ok": True, "path": str(reg_path), "message": f"تم تشغيل {clean}"}

        # Direct fallback for standard Microsoft Office applications on Windows
        if normalized.lower() in {"excel", "winword", "powerpnt", "msaccess", "outlook", "onenote"}:
            for off_dir in (
                r"C:\Program Files\Microsoft Office\root\Office16",
                r"C:\Program Files (x86)\Microsoft Office\root\Office16",
                r"C:\Program Files\Microsoft Office\Office16",
                r"C:\Program Files (x86)\Microsoft Office\Office16",
                r"C:\Program Files\Microsoft Office\Office15",
                r"C:\Program Files (x86)\Microsoft Office\Office15",
            ):
                cand = Path(off_dir) / f"{normalized}.exe"
                if cand.exists():
                    _launch_win_exe(cand, args)
                    return {"ok": True, "path": str(cand), "message": f"تم تشغيل {clean}"}

        shortcuts = _index_start_menu_apps()
        q_low = normalized.lower()
        exact = shortcuts.get(q_low)
        match_path = exact or next(
            (path for name, path in shortcuts.items() if q_low in name), None
        )
        if match_path:
            os.startfile(str(match_path))  # type: ignore[attr-defined]
            return {
                "ok": True,
                "path": str(match_path),
                "message": f"تم فتح {match_path.stem}",
            }

        # PowerShell Start-Process only succeeds silently if registered or executable exists
        ps_safe = normalized.replace("'", "''")
        proc = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                f"Start-Process -FilePath '{ps_safe}'",
            ],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0:
            return {"ok": True, "message": f"تم تشغيل {clean}"}

    return {"ok": False, "error": f"لم يتم العثور على التطبيق '{clean}'."}


def list_processes(filter_name: str | None = None, top_n: int = 20) -> dict[str, Any]:
    """List running processes sorted by memory usage."""
    q = (filter_name or "").strip().lower()
    items: list[dict[str, Any]] = []
    for proc in psutil.process_iter(["pid", "name", "memory_info"]):
        try:
            info = proc.info
            name = str(info.get("name") or "")
            if q and q not in name.lower():
                continue
            mem = info.get("memory_info")
            mem_mb = round((mem.rss if mem else 0) / (1024 * 1024), 1)
            items.append({"pid": info["pid"], "name": name, "memory_mb": mem_mb})
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    items.sort(key=lambda x: x["memory_mb"], reverse=True)
    return {"ok": True, "processes": items[: max(1, int(top_n))]}


def _match_processes(target: str) -> list[psutil.Process]:
    clean = target.strip()
    if clean.isdigit():
        pid = int(clean)
        try:
            return [psutil.Process(pid)]
        except psutil.NoSuchProcess:
            return []

    resolved = _resolve_alias(clean).lower()
    matched: list[psutil.Process] = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pname = str(proc.info.get("name") or "").lower()
            if pname == resolved or pname == f"{resolved}.exe" or resolved in pname:
                matched.append(proc)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return matched


def close_app(app_name: str, force: bool = False) -> dict[str, Any]:
    """Close running application processes safely (skipping protected system processes)."""
    targets = _match_processes(app_name)
    if not targets:
        return {"ok": False, "error": f"لا توجد عملية مفتوحة باسم '{app_name}'."}

    closed = 0
    for proc in targets:
        try:
            pname = proc.name().lower()
            if pname in CRITICAL_PROCESS_NAMES:
                continue
            if force:
                proc.kill()
            else:
                proc.terminate()
            closed += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    if closed == 0:
        return {"ok": False, "error": f"تعذّر إغلاق '{app_name}' (صلاحيات أو عملية محمية)."}
    return {"ok": True, "closed_count": closed, "message": f"تم إغلاق {app_name} ({closed})."}


def kill_process(target: str, force: bool = True) -> dict[str, Any]:
    """Terminate a process by PID or name after verifying it is not protected."""
    clean = str(target or "").strip()
    if clean.lower() in CRITICAL_PROCESS_NAMES:
        return {"ok": False, "error": f"ممنوع إيقاف عملية النظام المحمية: {clean}"}
    return close_app(clean, force=force)


def run_command(
    command: str, shell: str = "powershell", timeout_sec: int = 30
) -> dict[str, Any]:
    """Run a validated PowerShell or CMD command on Windows."""
    blocked, rule = is_command_blocked(command)
    if blocked:
        return {
            "ok": False,
            "blocked": True,
            "error": f"Blocked command matching rule '{rule}'.",
        }

    if shell == "cmd":
        argv = ["cmd", "/c", command]
    else:
        argv = ["powershell", "-NoProfile", "-NonInteractive", "-Command", command]

    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(1, min(120, int(timeout_sec))),
            check=False,
        )
        stdout = (proc.stdout or "").strip()[:6000]
        stderr = (proc.stderr or "").strip()[:3000]
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": stdout,
            "stderr": stderr,
            "message": stdout if proc.returncode == 0 else (stderr or f"Exit code {proc.returncode}"),
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"Command timed out after {timeout_sec}s."}
