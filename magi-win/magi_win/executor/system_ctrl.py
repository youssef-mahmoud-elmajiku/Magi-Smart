"""Windows system settings control: volume, brightness, network, clipboard, status, power."""

from __future__ import annotations

import ctypes
import re
import subprocess
import sys
from typing import Any

import psutil

from magi_win.vision.capture import get_active_window_info


def _get_audio_render_devices() -> tuple[list[dict[str, Any]], str]:
    """Return active Windows audio playback endpoints and the current default device ID."""
    if sys.platform != "win32":
        return [], ""
    from comtypes import CoInitialize, CoUninitialize
    from pycaw.pycaw import AudioUtilities

    CoInitialize()
    try:
        default_id = ""
        try:
            default_spk = AudioUtilities.GetSpeakers()
            if default_spk is not None:
                default_id = str(getattr(default_spk, "id", "") or "")
        except Exception:
            default_id = ""

        devices: list[dict[str, Any]] = []
        for dev in AudioUtilities.GetAllDevices():
            try:
                dev_id = str(getattr(dev, "id", "") or "")
                state = getattr(getattr(dev, "state", None), "value", None)
                name = str(getattr(dev, "FriendlyName", "") or "").strip()
                # {0.0.0.*} identifies render (output) endpoints; state == 1 means Active
                if dev_id.startswith("{0.0.0.") and state == 1 and name:
                    devices.append(
                        {
                            "id": dev_id,
                            "name": name,
                            "default": bool(default_id and dev_id == default_id),
                        }
                    )
            except Exception:
                continue
        return devices, default_id
    finally:
        CoUninitialize()


def _set_default_audio_endpoint(device_id: str) -> None:
    """Switch Windows default audio playback endpoint across all roles via IPolicyConfig."""
    import comtypes
    from comtypes import GUID, HRESULT, IUnknown, COMMETHOD
    from ctypes import POINTER, c_int
    from ctypes.wintypes import LPCWSTR

    class IPolicyConfig(IUnknown):
        _iid_ = GUID("{f8679f50-850a-41cf-9c72-430f290290c8}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetMixFormat", (["in"], LPCWSTR, "pwstrDeviceId"), (["out"], POINTER(ctypes.c_void_p), "ppFormat")),
            COMMETHOD([], HRESULT, "GetDeviceFormat", (["in"], LPCWSTR, "pwstrDeviceId"), (["in"], c_int, "bDefault"), (["out"], POINTER(ctypes.c_void_p), "ppFormat")),
            COMMETHOD([], HRESULT, "ResetDeviceFormat", (["in"], LPCWSTR, "pwstrDeviceId")),
            COMMETHOD([], HRESULT, "SetDeviceFormat", (["in"], LPCWSTR, "pwstrDeviceId"), (["in"], ctypes.c_void_p, "pEndpointFormat"), (["in"], ctypes.c_void_p, "MixFormat")),
            COMMETHOD([], HRESULT, "GetProcessingPeriod", (["in"], LPCWSTR, "pwstrDeviceId"), (["in"], c_int, "bDefault"), (["out"], POINTER(ctypes.c_longlong), "pmftDefaultPeriod"), (["out"], POINTER(ctypes.c_longlong), "pmftMinimumPeriod")),
            COMMETHOD([], HRESULT, "SetProcessingPeriod", (["in"], LPCWSTR, "pwstrDeviceId"), (["in"], POINTER(ctypes.c_longlong), "pmftPeriod")),
            COMMETHOD([], HRESULT, "GetShareMode", (["in"], LPCWSTR, "pwstrDeviceId"), (["out"], ctypes.c_void_p, "pMode")),
            COMMETHOD([], HRESULT, "SetShareMode", (["in"], LPCWSTR, "pwstrDeviceId"), (["in"], ctypes.c_void_p, "mode")),
            COMMETHOD([], HRESULT, "GetPropertyValue", (["in"], LPCWSTR, "pwstrDeviceId"), (["in"], ctypes.c_void_p, "key"), (["out"], ctypes.c_void_p, "pv")),
            COMMETHOD([], HRESULT, "SetPropertyValue", (["in"], LPCWSTR, "pwstrDeviceId"), (["in"], ctypes.c_void_p, "key"), (["in"], ctypes.c_void_p, "pv")),
            COMMETHOD([], HRESULT, "SetDefaultEndpoint", (["in"], LPCWSTR, "pwstrDeviceId"), (["in"], c_int, "eRole")),
            COMMETHOD([], HRESULT, "SetEndpointVisibility", (["in"], LPCWSTR, "pwstrDeviceId"), (["in"], c_int, "bVisible")),
        ]

    comtypes.CoInitialize()
    try:
        policy = comtypes.CoCreateInstance(
            GUID("{870af99c-171d-4f9e-af0d-e63df40c2bc9}"), IPolicyConfig
        )
        for role in (0, 1, 2):  # Console, Multimedia, Communications
            policy.SetDefaultEndpoint(device_id, role)
    finally:
        comtypes.CoUninitialize()


def _match_audio_device(devices: list[dict[str, Any]], query: str) -> dict[str, Any] | None:
    q = (query or "").strip().lower()
    if not q:
        return None
    # 1. Exact friendly name match
    for dev in devices:
        if dev["name"].lower() == q:
            return dev
    # 2. Inner device label prefix match: e.g. "Headphones (BT SPEAKER)" -> "BT SPEAKER" starts with "bt"
    for dev in devices:
        inner = re.search(r"\(([^)]+)\)", dev["name"])
        if inner and inner.group(1).strip().lower().startswith(q):
            return dev
    # 3. Friendly name prefix or substring match
    for dev in devices:
        if dev["name"].lower().startswith(q):
            return dev
    for dev in devices:
        if q in dev["name"].lower():
            return dev
    return None


def set_audio_device(
    device_name: str | None = None,
    action: str = "switch",
) -> dict[str, Any]:
    """List or switch default Windows audio playback / Bluetooth speaker output."""
    if sys.platform != "win32":
        return {"ok": False, "error": "Audio device control requires Windows."}
    try:
        devices, _ = _get_audio_render_devices()
    except Exception as exc:
        return {"ok": False, "error": f"تعذّر قراءة أجهزة الصوت: {exc}"}

    act = (action or "switch").lower()
    if act == "list" or not (device_name or "").strip():
        return {
            "ok": True,
            "devices": devices,
            "message": "تم العثور على " + ", ".join(d["name"] for d in devices)
            if devices
            else "لا توجد أجهزة صوت نشطة.",
        }

    target = _match_audio_device(devices, str(device_name or ""))
    if target is None:
        avail = ", ".join(d["name"] for d in devices) or "لا يوجد"
        return {
            "ok": False,
            "devices": devices,
            "error": (
                f"لم أجد جهاز صوت نشط يطابق '{device_name}'. "
                f"تأكد أن البلوتوث متصل بالجهاز. الأجهزة المتاحة حالياً: {avail}"
            ),
        }

    try:
        _set_default_audio_endpoint(target["id"])
        return {
            "ok": True,
            "switched_to": target["name"],
            "device_id": target["id"],
            "devices": devices,
            "message": f"تم تحويل مخرج الصوت إلى: {target['name']}",
        }
    except Exception as exc:
        return {"ok": False, "error": f"تعذّر تحويل الصوت إلى {target['name']}: {exc}"}


def set_volume(
    level: int | None = None,
    delta: int | None = None,
    mute: bool | None = None,
) -> dict[str, Any]:
    """Adjust master Windows speaker volume or mute state via pycaw."""
    if sys.platform != "win32":
        return {"ok": False, "error": "Volume control is only supported on Windows."}
    try:
        from comtypes import CLSCTX_ALL, CoInitialize, CoUninitialize
        from ctypes import POINTER, cast
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        CoInitialize()
        try:
            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            volume = cast(interface, POINTER(IAudioEndpointVolume))
            current = round(volume.GetMasterVolumeLevelScalar() * 100)

            if mute is not None:
                volume.SetMute(1 if mute else 0, None)
            if level is not None:
                target = max(0, min(100, int(level)))
                volume.SetMasterVolumeLevelScalar(target / 100.0, None)
                current = target
            elif delta is not None:
                target = max(0, min(100, current + int(delta)))
                volume.SetMasterVolumeLevelScalar(target / 100.0, None)
                current = target
            return {
                "ok": True,
                "volume": current,
                "muted": bool(volume.GetMute()),
                "message": f"الصوت الآن {current}%{' (مكتوم)' if volume.GetMute() else ''}",
            }
        finally:
            CoUninitialize()
    except Exception as exc:
        return {"ok": False, "error": f"تعذّر تعديل الصوت: {exc}"}


def set_brightness(
    level: int | None = None, delta: int | None = None
) -> dict[str, Any]:
    """Adjust internal display brightness using WMI."""
    if sys.platform != "win32":
        return {"ok": False, "error": "Brightness control is only supported on Windows."}
    ps_script = (
        "$m = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness -ErrorAction Stop;"
        "$curr = [int]$m.CurrentBrightness;"
    )
    if level is not None:
        target_expr = f"$target = [Math]::Max(0, [Math]::Min(100, {int(level)}));"
    elif delta is not None:
        target_expr = f"$target = [Math]::Max(0, [Math]::Min(100, $curr + ({int(delta)})));"
    else:
        return {"ok": False, "error": "Specify level or delta."}

    full_script = (
        ps_script
        + target_expr
        + "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods).WmiSetBrightness(1, $target);"
        + "Write-Output $target"
    )
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", full_script],
        capture_output=True,
        text=True,
        timeout=8,
        check=False,
    )
    if proc.returncode != 0:
        return {
            "ok": False,
            "error": "تعذّر تعديل السطوع (قد لا تدعم الشاشة الخارجية التحكم عبر WMI).",
        }
    val = proc.stdout.strip()
    return {"ok": True, "brightness": val, "message": f"تم ضبط السطوع على {val}%"}


def toggle_network(adapter: str, enabled: bool) -> dict[str, Any]:
    """Enable or disable Wi-Fi interface or Bluetooth service."""
    if sys.platform != "win32":
        return {"ok": False, "error": "Network toggling requires Windows."}
    if adapter == "wifi":
        state = "enable" if enabled else "disable"
        proc = subprocess.run(
            ["netsh", "interface", "set", "interface", "Wi-Fi", state],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode != 0:
            return {
                "ok": False,
                "error": proc.stderr.strip() or proc.stdout.strip() or "قد يتطلب صلاحيات مسؤول.",
            }
        return {"ok": True, "message": f"تم {'تشغيل' if enabled else 'إيقاف'} الواي فاي."}

    if adapter == "bluetooth":
        cmd = "Start-Service bthserv" if enabled else "Stop-Service bthserv -Force"
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", cmd],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode != 0:
            return {"ok": False, "error": proc.stderr.strip() or "يتطلب صلاحيات مسؤول."}
        return {"ok": True, "message": f"تم {'تشغيل' if enabled else 'إيقاف'} خدمة البلوتوث."}

    return {"ok": False, "error": f"Unknown adapter '{adapter}'."}


def get_system_status() -> dict[str, Any]:
    """Collect live CPU, RAM, battery, and foreground window details."""
    vm = psutil.virtual_memory()
    cpu = psutil.cpu_percent(interval=0.2)
    battery = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    active = get_active_window_info()
    return {
        "ok": True,
        "cpu_percent": round(cpu, 1),
        "ram_used_gb": round((vm.total - vm.available) / (1024**3), 2),
        "ram_total_gb": round(vm.total / (1024**3), 2),
        "ram_percent": round(vm.percent, 1),
        "battery_percent": round(battery.percent, 1) if battery else None,
        "power_plugged": bool(battery.power_plugged) if battery else None,
        "active_window": active.get("title", ""),
    }


def clipboard_action(action: str, text: str | None = None) -> dict[str, Any]:
    """Read or write Windows CF_UNICODETEXT clipboard safely via Win32 API."""
    if sys.platform != "win32":
        return {"ok": False, "error": "Clipboard helper requires Windows."}

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    cf_unicode = 13

    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.GetClipboardData.restype = ctypes.c_void_p
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p

    if not user32.OpenClipboard(None):
        return {"ok": False, "error": "Clipboard is busy."}
    try:
        if action == "get":
            handle = user32.GetClipboardData(cf_unicode)
            if not handle:
                return {"ok": True, "text": ""}
            ptr = kernel32.GlobalLock(handle)
            if not ptr:
                return {"ok": True, "text": ""}
            try:
                content = ctypes.wstring_at(ptr)
                return {"ok": True, "text": content}
            finally:
                kernel32.GlobalUnlock(handle)

        if action == "set":
            payload = str(text or "")
            raw_bytes = (payload + "\0").encode("utf-16-le")
            h_mem = kernel32.GlobalAlloc(0x0042, len(raw_bytes))
            ptr = kernel32.GlobalLock(h_mem)
            ctypes.memmove(ptr, raw_bytes, len(raw_bytes))
            kernel32.GlobalUnlock(h_mem)
            user32.EmptyClipboard()
            user32.SetClipboardData(cf_unicode, h_mem)
            return {"ok": True, "message": "تم النسخ للحافظة."}
    finally:
        user32.CloseClipboard()

    return {"ok": False, "error": f"Unknown clipboard action '{action}'."}


def power_action(action: str) -> dict[str, Any]:
    """Lock, sleep, restart, or shut down Windows."""
    if sys.platform != "win32":
        return {"ok": False, "error": "Power actions require Windows."}

    act = (action or "").lower()
    if act == "lock":
        ctypes.windll.user32.LockWorkStation()
        return {"ok": True, "message": "تم قفل الشاشة."}
    if act == "sleep":
        subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
        return {"ok": True, "message": "تم تفعيل وضع السكون."}
    if act == "restart":
        subprocess.Popen(["shutdown", "/r", "/t", "5"])
        return {"ok": True, "message": "سيتم إعادة تشغيل الجهاز خلال 5 ثوانٍ."}
    if act == "shutdown":
        subprocess.Popen(["shutdown", "/s", "/t", "5"])
        return {"ok": True, "message": "سيتم إيقاف تشغيل الجهاز خلال 5 ثوانٍ."}
    return {"ok": False, "error": f"Unsupported power action '{action}'."}
