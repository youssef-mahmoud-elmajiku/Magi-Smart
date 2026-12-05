"""Configuration and bridge token management for the Windows client."""

from __future__ import annotations

import json
import os
import secrets
from copy import deepcopy
from pathlib import Path
from typing import Any


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def app_data_dir() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    target = base / "Magi"
    target.mkdir(parents=True, exist_ok=True)
    return target


def get_or_create_bridge_token() -> str:
    """Resolve or generate a shared secret token used to authenticate with magi-brain."""
    env_tok = os.environ.get("MAGI_BRIDGE_TOKEN", "").strip()
    if env_tok:
        return env_tok
    token_file = app_data_dir() / "bridge.token"
    if token_file.exists():
        tok = token_file.read_text(encoding="utf-8").strip()
        if tok:
            return tok
    tok = secrets.token_urlsafe(32)
    token_file.write_text(tok, encoding="utf-8")
    return tok


def load_config() -> dict[str, Any]:
    """Load default config merged with optional Windows local override."""
    default_file = repo_root() / "config" / "magi.default.json"
    cfg: dict[str, Any] = {}
    if default_file.exists():
        cfg = json.loads(default_file.read_text(encoding="utf-8"))

    local_override = app_data_dir() / "config.json"
    if local_override.exists():
        cfg = _deep_merge(cfg, json.loads(local_override.read_text(encoding="utf-8")))
    return cfg


def save_local_config(updates: dict[str, Any]) -> dict[str, Any]:
    """Save partial config updates locally on Windows."""
    local_override = app_data_dir() / "config.json"
    current: dict[str, Any] = {}
    if local_override.exists():
        current = json.loads(local_override.read_text(encoding="utf-8"))
    merged = _deep_merge(current, updates)
    local_override.write_text(
        json.dumps(merged, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return load_config()
