"""SQLite offline retry queue so events are never lost if backend is unreachable."""

import json
import sqlite3
from typing import Any


class EventRetryQueue:
    def __init__(self, db_path: str = "edge_queue.db") -> None:
        self.db_path = db_path
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pending_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    payload_json TEXT NOT NULL,
                    snapshot_bytes BLOB,
                    clip_bytes BLOB,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

    def enqueue(self, payload: dict[str, Any], snapshot_bytes: bytes, clip_bytes: bytes) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO pending_events (payload_json, snapshot_bytes, clip_bytes) VALUES (?, ?, ?)",
                (json.dumps(payload), snapshot_bytes, clip_bytes),
            )

    def peek_all(self, limit: int = 20) -> list[tuple[int, dict[str, Any], bytes, bytes]]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT id, payload_json, snapshot_bytes, clip_bytes FROM pending_events ORDER BY id ASC LIMIT ?",
                (limit,),
            ).fetchall()
        return [(r[0], json.loads(r[1]), r[2] or b"", r[3] or b"") for r in rows]

    def delete(self, row_id: int) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM pending_events WHERE id = ?", (row_id,))
