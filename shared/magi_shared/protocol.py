"""WebSocket JSON-RPC message protocol shared between magi-brain and magi-win."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class MessageType(str, Enum):
    """Canonical message types exchanged across the WSL2-Windows WebSocket bridge."""

    # Client -> Brain
    AUTH = "auth"
    USER_COMMAND = "user_command"
    VOICE_AUDIO = "voice_audio"
    TOOL_RESULT = "tool_result"
    CONFIRM_RESPONSE = "confirm_response"
    ABORT_TASK = "abort_task"
    UPDATE_CONFIG = "update_config"
    PING = "ping"

    # Brain -> Client
    AUTH_OK = "auth_ok"
    AUTH_ERROR = "auth_error"
    STATUS_UPDATE = "status_update"
    STREAM_TOKEN = "stream_token"
    ASSISTANT_RESPONSE = "assistant_response"
    VOICE_RESPONSE = "voice_response"
    TOOL_CALL = "tool_call"
    CONFIRM_REQUEST = "confirm_request"
    ERROR = "error"
    PONG = "pong"


@dataclass
class MagiMessage:
    """Envelope for every WebSocket message between brain and Windows client."""

    type: str
    payload: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    task_id: str | None = None
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_json(self) -> str:
        """Serialize message envelope to JSON string."""
        return json.dumps(asdict(self), ensure_ascii=False)

    def to_dict(self) -> dict[str, Any]:
        """Convert message envelope to dictionary."""
        return asdict(self)


def make_message(
    msg_type: MessageType | str,
    payload: dict[str, Any] | None = None,
    *,
    task_id: str | None = None,
    msg_id: str | None = None,
) -> MagiMessage:
    """Create a validated MagiMessage instance."""
    type_str = msg_type.value if isinstance(msg_type, MessageType) else str(msg_type)
    return MagiMessage(
        type=type_str,
        payload=payload or {},
        id=msg_id or uuid.uuid4().hex,
        task_id=task_id,
    )


def parse_message(raw: str | dict[str, Any]) -> MagiMessage:
    """Deserialize a raw JSON string or dict into a MagiMessage."""
    data = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(data, dict) or "type" not in data:
        raise ValueError("Invalid MagiMessage: missing 'type' field")
    return MagiMessage(
        type=str(data["type"]),
        payload=dict(data.get("payload") or {}),
        id=str(data.get("id") or uuid.uuid4().hex),
        task_id=data.get("task_id"),
        timestamp=str(
            data.get("timestamp") or datetime.now(timezone.utc).isoformat()
        ),
    )
