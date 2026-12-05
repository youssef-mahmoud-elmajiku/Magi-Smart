"""Windows-side defense-in-depth safety gate before executing any tool."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from magi_shared.safety import SafetyDecision, SafetyPolicy, evaluate_tool_risk

from magi_win.security.kill_switch import KillSwitch


class SafetyGate:
    """Enforces risk policies, denylists, and local confirmation on Windows."""

    def __init__(
        self,
        policy: SafetyPolicy | None = None,
        kill_switch: KillSwitch | None = None,
        confirm_callback: Callable[[str, dict[str, Any], SafetyDecision], bool] | None = None,
    ) -> None:
        self.policy = policy or SafetyPolicy()
        self.kill_switch = kill_switch or KillSwitch()
        self.confirm_callback = confirm_callback

    def check(
        self,
        tool_name: str,
        args: dict[str, Any],
        *,
        already_confirmed: bool = False,
    ) -> SafetyDecision:
        if self.kill_switch.is_aborted():
            return SafetyDecision(
                allowed=False,
                risk=evaluate_tool_risk(tool_name, args, self.policy).risk,
                requires_confirmation=False,
                reason="Emergency kill switch is active.",
                blocked_rule="kill_switch",
            )

        decision = evaluate_tool_risk(tool_name, args, self.policy)
        if not decision.allowed:
            return decision

        if decision.requires_confirmation and not already_confirmed:
            if self.confirm_callback is None:
                return SafetyDecision(
                    allowed=False,
                    risk=decision.risk,
                    requires_confirmation=True,
                    reason="Confirmation required by Windows SafetyGate.",
                    blocked_rule="unconfirmed_action",
                )
            approved = self.confirm_callback(tool_name, args, decision)
            if not approved:
                return SafetyDecision(
                    allowed=False,
                    risk=decision.risk,
                    requires_confirmation=True,
                    reason="User declined action at Windows SafetyGate.",
                    blocked_rule="user_declined",
                )
        return decision
