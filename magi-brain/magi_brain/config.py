"""Configuration management for magi-brain running in Ubuntu WSL2."""

from __future__ import annotations

import json
import os
import secrets
from copy import deepcopy
from pathlib import Path
from typing import Any


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def get_bridge_token(data_dir: Path | None = None) -> str:
    """Resolve the shared bridge token from env or persistent local file."""
    env_token = os.environ.get("MAGI_BRIDGE_TOKEN", "").strip()
    if env_token:
        return env_token
    base_dir = data_dir or Path("~/.local/share/magi").expanduser()
    base_dir.mkdir(parents=True, exist_ok=True)
    token_file = base_dir / "bridge.token"
    if token_file.exists():
        token = token_file.read_text(encoding="utf-8").strip()
        if token:
            return token
    token = secrets.token_urlsafe(32)
    token_file.write_text(token, encoding="utf-8")
    try:
        os.chmod(token_file, 0o600)
    except OSError:
        pass
    return token


def load_config(config_path: str | Path | None = None) -> dict[str, Any]:
    """Load default config merged with optional user overrides."""
    default_file = _repo_root() / "config" / "magi.default.json"
    config: dict[str, Any] = {}
    if default_file.exists():
        config = json.loads(default_file.read_text(encoding="utf-8"))

    candidate = Path(
        config_path
        or os.environ.get("MAGI_CONFIG_PATH")
        or Path("~/.config/magi/config.json").expanduser()
    )
    if candidate.exists():
        user_cfg = json.loads(candidate.read_text(encoding="utf-8"))
        config = _deep_merge(config, user_cfg)

    if os.environ.get("MAGI_OLLAMA_URL"):
        config.setdefault("llm", {})["ollama_url"] = os.environ["MAGI_OLLAMA_URL"]
    if os.environ.get("MAGI_TEXT_MODEL"):
        config.setdefault("llm", {})["text_model"] = os.environ["MAGI_TEXT_MODEL"]
    if os.environ.get("MAGI_BRIDGE_PORT"):
        config.setdefault("bridge", {})["port"] = int(os.environ["MAGI_BRIDGE_PORT"])
    if os.environ.get("MAGI_DB_PATH"):
        config.setdefault("memory", {})["db_path"] = os.environ["MAGI_DB_PATH"]

    return config


def save_user_config(updates: dict[str, Any], config_path: Path | None = None) -> dict[str, Any]:
    """Persist partial config updates to the user config file and return merged config."""
    target = config_path or Path(
        os.environ.get("MAGI_CONFIG_PATH") or Path("~/.config/magi/config.json").expanduser()
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    current_user: dict[str, Any] = {}
    if target.exists():
        current_user = json.loads(target.read_text(encoding="utf-8"))
    merged_user = _deep_merge(current_user, updates)
    target.write_text(json.dumps(merged_user, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass
    return load_config(target)
