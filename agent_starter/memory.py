"""Session memory on SQLite.

One table, one row per message. Swap the storage for Postgres or a hosted
memory service later; the agent only calls add() / history() / clear().
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT    NOT NULL,
    created_at REAL    NOT NULL,
    payload    TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);
"""


class SQLiteMemory:
    def __init__(self, path: str | Path = "agent_memory.sqlite3") -> None:
        self.path = str(path)
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def add(self, session_id: str, message: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO messages(session_id, created_at, payload) VALUES (?, ?, ?)",
                (session_id, time.time(), json.dumps(message, ensure_ascii=False)),
            )

    def history(self, session_id: str, limit: int = 40) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload FROM messages WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        return [json.loads(r["payload"]) for r in reversed(rows)]

    def clear(self, session_id: str) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        return cur.rowcount

    def sessions(self) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT session_id, COUNT(*) AS n FROM messages GROUP BY session_id ORDER BY MAX(id) DESC"
            ).fetchall()
        return [f"{r['session_id']} ({r['n']} messages)" for r in rows]
