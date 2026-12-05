"""Central Windows tool dispatcher with SafetyGate enforcement."""

from __future__ import annotations

import asyncio
from typing import Any

from magi_win.executor import apps_procs, files_typing, search_local, system_ctrl
from magi_win.executor.browser_ctrl import BrowserController
from magi_win.security.gate import SafetyGate
from magi_win.vision.capture import focus_window_by_title, list_visible_windows
from magi_win.vision.input_ctrl import perform_mouse_action, send_hotkey
from magi_win.vision.som_ocr import ScreenObserver


class WindowsExecutor:
    """Executes all Windows-target tool calls safely and uniformly."""

    def __init__(self, safety_gate: SafetyGate | None = None) -> None:
        self.safety_gate = safety_gate or SafetyGate()
        self.observer = ScreenObserver()
        self.browser = BrowserController()

    async def execute(
        self,
        tool_name: str,
        args: dict[str, Any] | None = None,
        *,
        already_confirmed: bool = False,
    ) -> dict[str, Any]:
        params = dict(args or {})
        decision = self.safety_gate.check(
            tool_name, params, already_confirmed=already_confirmed
        )
        if not decision.allowed:
            return {"ok": False, "blocked": True, "error": decision.reason}

        try:
            if tool_name == "browser_open":
                return await self.browser.open_url(
                    str(params.get("url") or ""),
                    managed=bool(params.get("managed", False)),
                )
            if tool_name == "browser_action":
                return await self.browser.action(
                    str(params.get("action") or ""),
                    selector=params.get("selector"),
                    value=params.get("value"),
                )
            return await asyncio.to_thread(self._execute_sync, tool_name, params)
        except Exception as exc:
            return {"ok": False, "error": f"Execution error in '{tool_name}': {exc}"}

    def _execute_sync(self, tool_name: str, params: dict[str, Any]) -> dict[str, Any]:
        ks = self.safety_gate.kill_switch

        if tool_name == "open_app":
            return apps_procs.open_app(str(params.get("query") or ""), params.get("args"))
        if tool_name == "close_app":
            return apps_procs.close_app(
                str(params.get("app_name") or ""), force=bool(params.get("force", False))
            )
        if tool_name == "list_processes":
            return apps_procs.list_processes(
                params.get("filter_name"), int(params.get("top_n", 20))
            )
        if tool_name == "kill_process":
            return apps_procs.kill_process(
                str(params.get("target") or ""), force=bool(params.get("force", True))
            )
        if tool_name == "run_command":
            return apps_procs.run_command(
                str(params.get("command") or ""),
                shell=str(params.get("shell", "powershell")),
                timeout_sec=int(params.get("timeout_sec", 30)),
            )

        if tool_name == "create_file":
            return files_typing.create_file(
                str(params.get("path") or ""),
                content=str(params.get("content") or ""),
                overwrite=bool(params.get("overwrite", False)),
            )
        if tool_name == "read_file":
            return files_typing.read_file(
                str(params.get("path") or ""), max_chars=int(params.get("max_chars", 8000))
            )
        if tool_name == "create_folder":
            return files_typing.create_folder(str(params.get("path") or ""))
        if tool_name == "move_or_rename":
            return files_typing.move_or_rename(
                str(params.get("src") or ""), str(params.get("dst") or "")
            )
        if tool_name == "delete_path":
            return files_typing.delete_path(
                str(params.get("path") or ""),
                to_recycle_bin=bool(params.get("to_recycle_bin", True)),
            )
        if tool_name == "list_directory":
            return files_typing.list_directory(
                str(params.get("path") or "~"), params.get("pattern")
            )
        if tool_name == "create_office_doc":
            return files_typing.create_office_doc(
                str(params.get("path") or ""),
                str(params.get("doc_type") or "docx"),
                title=str(params.get("title") or ""),
                body=str(params.get("body") or ""),
                rows=params.get("rows"),
            )
        if tool_name == "type_text":
            return files_typing.type_text(
                str(params.get("text") or ""),
                window_title=params.get("window_title"),
                press_enter=bool(params.get("press_enter", False)),
                kill_switch=ks,
            )
        if tool_name == "press_hotkey":
            if params.get("window_title"):
                focus_window_by_title(str(params["window_title"]))
            send_hotkey([str(k) for k in params.get("keys") or []])
            return {"ok": True, "message": "تم إرسال الاختصار."}

        if tool_name == "set_volume":
            return system_ctrl.set_volume(
                level=params.get("level"),
                delta=params.get("delta"),
                mute=params.get("mute"),
            )
        if tool_name == "set_brightness":
            return system_ctrl.set_brightness(
                level=params.get("level"), delta=params.get("delta")
            )
        if tool_name == "toggle_network":
            return system_ctrl.toggle_network(
                str(params.get("adapter") or ""), bool(params.get("enabled", True))
            )
        if tool_name == "get_system_status":
            return system_ctrl.get_system_status()
        if tool_name == "clipboard_action":
            return system_ctrl.clipboard_action(
                str(params.get("action") or "get"), params.get("text")
            )
        if tool_name == "power_action":
            return system_ctrl.power_action(str(params.get("action") or ""))
        if tool_name == "set_audio_device":
            return system_ctrl.set_audio_device(
                device_name=params.get("device_name"),
                action=str(params.get("action") or "switch"),
            )
        if tool_name == "play_media":
            return self.browser.play_media(
                query=str(params.get("query") or ""),
                platform=str(params.get("platform") or "youtube"),
                autoplay=bool(params.get("autoplay", True)),
            )

        if tool_name == "search_local_files":
            return search_local.search_local_files(
                str(params.get("query") or ""),
                root=params.get("root"),
                extension=params.get("extension"),
                content_match=bool(params.get("content_match", False)),
                limit=int(params.get("limit", 25)),
            )

        if tool_name == "observe_screen":
            return self.observer.observe(
                include_screenshot=bool(params.get("include_screenshot", True)),
                include_uia=bool(params.get("include_uia", True)),
                include_ocr_som=bool(params.get("include_ocr_som", True)),
                save_path=params.get("save_path"),
            )
        if tool_name == "mouse_action":
            x, y = params.get("x"), params.get("y")
            if params.get("element_id") is not None:
                resolved = self.observer.resolve_element(int(params["element_id"]))
                if resolved is None:
                    return {
                        "ok": False,
                        "error": f"Element ID {params['element_id']} not found. Call observe_screen first.",
                    }
                x, y = resolved
            return perform_mouse_action(
                action=str(params.get("action") or "click"),
                x=x,
                y=y,
                end_x=params.get("end_x"),
                end_y=params.get("end_y"),
                clicks=int(params.get("clicks", 1)),
                kill_switch=ks,
            )
        if tool_name == "focus_window":
            return focus_window_by_title(str(params.get("title_query") or ""))
        if tool_name == "list_windows":
            return {"ok": True, "windows": list_visible_windows()}

        return {"ok": False, "error": f"Unknown Windows tool '{tool_name}'."}
