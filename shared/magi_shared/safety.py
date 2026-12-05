"""Safety risk classification, denylist checks, and policy enforcement for Magi."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class RiskLevel(str, Enum):
    """Execution risk classification for desktop and system tools."""

    SAFE = "safe"
    LOW = "low"
    MEDIUM = "medium"
    CRITICAL = "critical"


@dataclass
class SafetyPolicy:
    """Configurable confirmation behavior and write boundaries."""

    confirm_medium: bool = False
    confirm_critical: bool = True
    recycle_bin_by_default: bool = True
    allowed_write_roots: list[str] = field(default_factory=list)


@dataclass
class SafetyDecision:
    """Result of evaluating a proposed tool invocation against safety rules."""

    allowed: bool
    risk: RiskLevel
    requires_confirmation: bool
    reason: str
    blocked_rule: str | None = None


CRITICAL_PROCESS_NAMES: frozenset[str] = frozenset(
    {
        "csrss.exe",
        "wininit.exe",
        "winlogon.exe",
        "lsass.exe",
        "services.exe",
        "smss.exe",
        "svchost.exe",
        "system",
        "registry",
        "dwm.exe",
        "ntoskrnl.exe",
        "memory compression",
    }
)

_BLOCKED_COMMAND_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "recursive_root_delete_unix",
        re.compile(r"\brm\s+-[^\s]*r[^\s]*f[^\s]*\s+/(?:\s|$|\*)", re.IGNORECASE),
    ),
    (
        "recursive_drive_delete_win",
        re.compile(
            r"\b(?:del|erase|rmdir|rd)\b[^\n]*(?:/s|/q)[^\n]*\b[a-z]:\\",
            re.IGNORECASE,
        ),
    ),
    (
        "powershell_root_remove",
        re.compile(
            r"\bRemove-Item\b[^\n]*-Recurse[^\n]*\b[a-z]:\\(?:\s|$|\"|\*)",
            re.IGNORECASE,
        ),
    ),
    (
        "disk_format_or_partition",
        re.compile(r"(?:\bformat\s+[a-z]:|\bmkfs\.|\bdiskpart\b|\bdd\s+if=)", re.IGNORECASE),
    ),
    (
        "fork_bomb",
        re.compile(r":\(\)\s*\{\s*:\|:&\s*\}\s*;:", re.IGNORECASE),
    ),
    (
        "registry_hklm_delete",
        re.compile(r"\breg\s+delete\s+HKLM\\", re.IGNORECASE),
    ),
    (
        "remote_pipe_exec",
        re.compile(
            r"\b(?:curl|wget|irm|Invoke-RestMethod)\b[^\n]*\|\s*(?:sh|bash|iex|Invoke-Expression)\b",
            re.IGNORECASE,
        ),
    ),
)

_READ_ONLY_COMMAND_PREFIXES: tuple[str, ...] = (
    "dir",
    "ls",
    "pwd",
    "echo",
    "whoami",
    "hostname",
    "date",
    "ver",
    "get-date",
    "get-location",
    "get-childitem",
    "get-process",
    "get-service",
    "ipconfig",
    "systeminfo",
    "tasklist",
    "where",
    "which",
)


def is_command_blocked(command: str) -> tuple[bool, str | None]:
    """Check whether a shell command matches any destructive denylist rule."""
    normalized = (command or "").strip()
    if not normalized:
        return True, "empty_command"
    for rule_name, pattern in _BLOCKED_COMMAND_PATTERNS:
        if pattern.search(normalized):
            return True, rule_name
    return False, None


def _is_read_only_command(command: str) -> bool:
    """Return True if a command is a simple read-only inspection without chaining."""
    stripped = command.strip()
    if any(token in stripped for token in ("&&", "||", ";", "|", ">", ">>", "`", "$(")):
        return False
    first_word = stripped.split()[0].lower() if stripped.split() else ""
    return first_word in _READ_ONLY_COMMAND_PREFIXES


def evaluate_tool_risk(
    tool_name: str,
    args: dict[str, Any] | None = None,
    policy: SafetyPolicy | None = None,
) -> SafetyDecision:
    """Classify tool invocation risk and determine if confirmation or blocking applies."""
    args = args or {}
    policy = policy or SafetyPolicy()

    if tool_name == "run_command":
        cmd = str(args.get("command") or "")
        blocked, rule = is_command_blocked(cmd)
        if blocked:
            return SafetyDecision(
                allowed=False,
                risk=RiskLevel.CRITICAL,
                requires_confirmation=False,
                reason=f"Blocked destructive command matching rule '{rule}'.",
                blocked_rule=rule,
            )
        if _is_read_only_command(cmd):
            return SafetyDecision(
                allowed=True,
                risk=RiskLevel.SAFE,
                requires_confirmation=False,
                reason="Read-only inspection command.",
            )
        return SafetyDecision(
            allowed=True,
            risk=RiskLevel.CRITICAL,
            requires_confirmation=policy.confirm_critical,
            reason="Arbitrary shell command execution requires confirmation.",
        )

    if tool_name == "kill_process":
        target = str(args.get("target") or "").strip().lower()
        if target in CRITICAL_PROCESS_NAMES or target.rstrip(".exe") in {
            p.rstrip(".exe") for p in CRITICAL_PROCESS_NAMES
        }:
            return SafetyDecision(
                allowed=False,
                risk=RiskLevel.CRITICAL,
                requires_confirmation=False,
                reason=f"Cannot terminate protected Windows system process '{target}'.",
                blocked_rule="protected_system_process",
            )
        return SafetyDecision(
            allowed=True,
            risk=RiskLevel.CRITICAL,
            requires_confirmation=policy.confirm_critical,
            reason=f"Terminating process '{target}' can discard unsaved work.",
        )

    if tool_name == "delete_path":
        return SafetyDecision(
            allowed=True,
            risk=RiskLevel.CRITICAL,
            requires_confirmation=policy.confirm_critical,
            reason="Deleting files or folders requires explicit user confirmation.",
        )

    if tool_name == "power_action":
        action = str(args.get("action") or "").lower()
        if action in {"shutdown", "restart"}:
            return SafetyDecision(
                allowed=True,
                risk=RiskLevel.CRITICAL,
                requires_confirmation=policy.confirm_critical,
                reason=f"Power action '{action}' disrupts active sessions.",
            )
        return SafetyDecision(
            allowed=True,
            risk=RiskLevel.MEDIUM,
            requires_confirmation=policy.confirm_medium,
            reason=f"Power action '{action}' changes session state.",
        )

    if tool_name in {"close_app", "move_or_rename", "toggle_network", "browser_action"}:
        if tool_name == "browser_action" and str(args.get("action") or "") in {
            "extract_text",
            "screenshot",
        }:
            return SafetyDecision(
                allowed=True,
                risk=RiskLevel.SAFE,
                requires_confirmation=False,
                reason="Read-only browser inspection.",
            )
        return SafetyDecision(
            allowed=True,
            risk=RiskLevel.MEDIUM,
            requires_confirmation=policy.confirm_medium,
            reason=f"Tool '{tool_name}' modifies application or system state.",
        )

    if tool_name == "create_file" and bool(args.get("overwrite")):
        return SafetyDecision(
            allowed=True,
            risk=RiskLevel.MEDIUM,
            requires_confirmation=policy.confirm_medium,
            reason="Overwriting an existing file.",
        )

    if tool_name in {
        "list_processes",
        "read_file",
        "list_directory",
        "get_system_status",
        "search_local_files",
        "web_search",
        "fetch_webpage",
        "observe_screen",
        "list_windows",
    }:
        return SafetyDecision(
            allowed=True,
            risk=RiskLevel.SAFE,
            requires_confirmation=False,
            reason="Read-only observation or search tool.",
        )

    if tool_name == "set_audio_device" and str(args.get("action") or "switch") == "list":
        return SafetyDecision(
            allowed=True,
            risk=RiskLevel.SAFE,
            requires_confirmation=False,
            reason="Listing audio output devices.",
        )

    if tool_name == "clipboard_action" and str(args.get("action") or "get") == "get":
        return SafetyDecision(
            allowed=True,
            risk=RiskLevel.SAFE,
            requires_confirmation=False,
            reason="Reading clipboard content.",
        )

    return SafetyDecision(
        allowed=True,
        risk=RiskLevel.LOW,
        requires_confirmation=False,
        reason="Standard desktop automation action.",
    )
