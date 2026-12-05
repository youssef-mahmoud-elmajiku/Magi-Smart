"""SQLite persistence for tasks, security audit logs, macros, and settings."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class MemoryStore:
    """Thread-safe SQLite storage for Magi Brain history, audit logs, and macros."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path).expanduser()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    user_input TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'text',
                    status TEXT NOT NULL DEFAULT 'running',
                    final_response TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    finished_at TEXT
                );

                CREATE TABLE IF NOT EXISTS audit_log (
                    id TEXT PRIMARY KEY,
                    task_id TEXT,
                    tool_name TEXT NOT NULL,
                    args_json TEXT NOT NULL,
                    risk_level TEXT NOT NULL,
                    approved INTEGER NOT NULL,
                    success INTEGER NOT NULL,
                    output_summary TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS macros (
                    name TEXT PRIMARY KEY,
                    triggers_json TEXT NOT NULL,
                    steps_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS kv_settings (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )

    def create_task(self, user_input: str, source: str = "text", task_id: str | None = None) -> str:
        tid = task_id or uuid.uuid4().hex
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO tasks (id, user_input, source, status, created_at)
                VALUES (?, ?, ?, 'running', ?)
                """,
                (tid, user_input, source, _utc_now()),
            )
        return tid

    def finish_task(self, task_id: str, status: str, final_response: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE tasks
                SET status = ?, final_response = ?, finished_at = ?
                WHERE id = ?
                """,
                (status, final_response, _utc_now(), task_id),
            )

    def list_tasks(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def log_tool_call(
        self,
        *,
        task_id: str | None,
        tool_name: str,
        args: dict[str, Any],
        risk_level: str,
        approved: bool,
        success: bool,
        output_summary: str,
    ) -> str:
        entry_id = uuid.uuid4().hex
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_log
                (id, task_id, tool_name, args_json, risk_level, approved, success, output_summary, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry_id,
                    task_id,
                    tool_name,
                    json.dumps(args, ensure_ascii=False),
                    risk_level,
                    1 if approved else 0,
                    1 if success else 0,
                    output_summary[:2000],
                    _utc_now(),
                ),
            )
        return entry_id

    def list_audit_logs(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_log ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        results: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["args"] = json.loads(item.pop("args_json", "{}") or "{}")
            item["approved"] = bool(item["approved"])
            item["success"] = bool(item["success"])
            results.append(item)
        return results

    def save_macro(
        self, name: str, triggers: list[str], steps: list[dict[str, Any]]
    ) -> dict[str, Any]:
        now = _utc_now()
        clean_name = name.strip()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT created_at FROM macros WHERE name = ?", (clean_name,)
            ).fetchone()
            created_at = existing["created_at"] if existing else now
            conn.execute(
                """
                INSERT INTO macros (name, triggers_json, steps_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    triggers_json = excluded.triggers_json,
                    steps_json = excluded.steps_json,
                    updated_at = excluded.updated_at
                """,
                (
                    clean_name,
                    json.dumps(triggers, ensure_ascii=False),
                    json.dumps(steps, ensure_ascii=False),
                    created_at,
                    now,
                ),
            )
        return {
            "name": clean_name,
            "triggers": triggers,
            "steps": steps,
            "updated_at": now,
        }

    def list_macros(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM macros ORDER BY updated_at DESC").fetchall()
        return [
            {
                "name": row["name"],
                "triggers": json.loads(row["triggers_json"]),
                "steps": json.loads(row["steps_json"]),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]

    def find_macro(self, query: str) -> dict[str, Any] | None:
        normalized = query.strip().lower()
        if not normalized:
            return None
        for macro in self.list_macros():
            if macro["name"].strip().lower() == normalized:
                return macro
            for trig in macro["triggers"]:
                if trig.strip().lower() == normalized:
                    return macro
        return None
