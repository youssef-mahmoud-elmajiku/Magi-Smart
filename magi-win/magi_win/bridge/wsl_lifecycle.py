"""WSL2 Ubuntu lifecycle launcher so Windows Zayn starts and monitors magi-brain."""

from __future__ import annotations

import subprocess
import time
import urllib.error
import urllib.request
from typing import Any


def is_brain_healthy(host: str = "127.0.0.1", port: int = 8765, timeout: float = 1.5) -> bool:
    """Return True if magi-brain /health responds HTTP 200."""
    url = f"http://{host}:{port}/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def start_wsl_brain(
    config: dict[str, Any], token: str, *, replace: bool = False
) -> subprocess.Popen[str] | None:
    """Ensure WSL2 Ubuntu is booted and start magi-brain in the background."""
    bridge = config.get("bridge") or {}
    host = str(bridge.get("host", "127.0.0.1"))
    port = int(bridge.get("port", 8765))
    distro = str(bridge.get("wsl_distro", "Ubuntu"))
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    if replace:
        # Stop any stale magi_brain daemon so code & config changes take effect immediately
        subprocess.run(
            ["wsl", "-d", distro, "--", "bash", "-lc", "pkill -f '[p]ython.*magi_brain\\.main' 2>/dev/null || true"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=6,
            check=False,
            creationflags=creation_flags,
        )
        time.sleep(0.35)
    elif is_brain_healthy(host, port):
        return None

    wsl_proj = str(bridge.get("project_wsl_path", "/mnt/e/pro/smart"))
    launch_cmd = (
        f"export MAGI_BRIDGE_TOKEN='{token}'; "
        f"export MAGI_PROJECT_DIR='{wsl_proj}'; "
        f"export MAGI_BRIDGE_PORT='{port}'; "
        f"sed -i 's/\\r$//' '{wsl_proj}/magi-brain/scripts/start_brain.sh' 2>/dev/null || true; "
        f"bash '{wsl_proj}/magi-brain/scripts/start_brain.sh'"
    )
    return subprocess.Popen(
        ["wsl", "-d", distro, "--", "bash", "-lc", launch_cmd],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        text=True,
        creationflags=creation_flags,
    )


def wait_for_brain(
    host: str = "127.0.0.1", port: int = 8765, max_wait_sec: float = 20.0
) -> bool:
    """Poll magi-brain /health until ready or timeout."""
    deadline = time.monotonic() + max_wait_sec
    while time.monotonic() < deadline:
        if is_brain_healthy(host, port, timeout=1.0):
            return True
        time.sleep(0.5)
    return False
