"""SQLite event ledger and offline upload queue for the edge agent.

Every alert is written here the moment it is detected (metadata and snapshot), before its clip is
finished, so a crash or power cut during the 10-second post-event recording does not lose it.
Each event gets a sequence number from a persistent ledger; the agent reports its last number,
the numbers still queued and the numbers the server refused, so the server can name any event
that was lost (Phase 3: "0 lost events" is measured, not assumed).
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from typing import Any, Iterator, Optional

from edge_core.ledger import compress_ranges, expand_ranges  # noqa: F401  (expand_ranges re-exported)

READY = "ready"
RECORDING = "recording"  # clip still being captured; uploaded once the clip is attached


def retry_delay(attempts: int) -> float:
    """2, 4, 8 ... seconds, capped at 60 s, for network errors and server errors."""
    return float(min(60, 2 ** max(1, attempts)))


class EventRetryQueue:
    def __init__(self, db_path: str = "edge_queue.db", max_queue_mb: float = 1024.0) -> None:
        self.db_path = db_path
        self.max_queue_bytes = int(max_queue_mb * 1024 * 1024)
        self._lock = threading.Lock()  # one writer at a time across camera threads
        self._init_db()
        self.recovered_unfinished = self._recover_unfinished()

    # -- setup ---------------------------------------------------------------------------------
    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """One short-lived connection: commit on success, roll back on error, always close."""
        conn = sqlite3.connect(self.db_path, timeout=30)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=FULL")  # an event written here survives a power cut
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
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
            cols = {r[1] for r in conn.execute("PRAGMA table_info(pending_events)")}
            for name, ddl in (
                ("state", "TEXT NOT NULL DEFAULT 'ready'"),
                ("seq", "INTEGER"),
                ("attempts", "INTEGER NOT NULL DEFAULT 0"),
                ("next_try_at", "REAL NOT NULL DEFAULT 0"),
                ("last_error", "TEXT"),
            ):
                if name not in cols:
                    conn.execute(f"ALTER TABLE pending_events ADD COLUMN {name} {ddl}")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS rejected_events (
                       id INTEGER PRIMARY KEY AUTOINCREMENT, seq INTEGER, payload_json TEXT NOT NULL,
                       status_code INTEGER, error TEXT, rejected_at REAL NOT NULL)"""
            )
            conn.execute("CREATE TABLE IF NOT EXISTS ledger (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
            if conn.execute("SELECT 1 FROM ledger WHERE name='ledger_id'").fetchone() is None:
                conn.execute("INSERT INTO ledger (name, value) VALUES ('ledger_id', ?)", (uuid.uuid4().hex,))
            for name in ("last_seq", "clips_dropped", "snapshots_dropped"):
                conn.execute("INSERT OR IGNORE INTO ledger (name, value) VALUES (?, '0')", (name,))

    def _recover_unfinished(self) -> int:
        """Rows left in 'recording' by a crash or power cut are sent without their clip."""
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT id, payload_json FROM pending_events WHERE state=?", (RECORDING,)).fetchall()
            for row_id, raw in rows:
                payload = json.loads(raw)
                payload.setdefault("meta_json", {})["clip_missing"] = "agent stopped before the clip was finished"
                conn.execute("UPDATE pending_events SET state=?, payload_json=? WHERE id=?",
                             (READY, json.dumps(payload), row_id))
        return len(rows)

    @property
    def ledger_id(self) -> str:
        with self._connect() as conn:
            return conn.execute("SELECT value FROM ledger WHERE name='ledger_id'").fetchone()[0]

    def _counter(self, conn: sqlite3.Connection, name: str) -> int:
        return int(conn.execute("SELECT value FROM ledger WHERE name=?", (name,)).fetchone()[0])

    def _bump(self, conn: sqlite3.Connection, name: str, by: int = 1) -> int:
        value = self._counter(conn, name) + by
        conn.execute("UPDATE ledger SET value=? WHERE name=?", (str(value), name))
        return value

    # -- writing -------------------------------------------------------------------------------
    def add(self, payload: dict[str, Any], snapshot_bytes: bytes = b"", clip_bytes: bytes = b"",
            clip_pending: bool = False) -> int:
        """Persist one event now; returns its row id. With clip_pending the clip is attached later."""
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            seq = self._bump(conn, "last_seq")
            body = dict(payload)
            body["delivery"] = {"ledger": self._ledger_id_conn(conn), "seq": seq}
            cur = conn.execute(
                "INSERT INTO pending_events (payload_json, snapshot_bytes, clip_bytes, state, seq) VALUES (?, ?, ?, ?, ?)",
                (json.dumps(body), snapshot_bytes or None, clip_bytes or None, RECORDING if clip_pending else READY, seq),
            )
            row_id = int(cur.lastrowid)
        self._enforce_cap()
        return row_id

    def _ledger_id_conn(self, conn: sqlite3.Connection) -> str:
        return conn.execute("SELECT value FROM ledger WHERE name='ledger_id'").fetchone()[0]

    def enqueue(self, payload: dict[str, Any], snapshot_bytes: bytes, clip_bytes: bytes) -> None:
        """Older call sites: an event whose media is already complete."""
        self.add(payload, snapshot_bytes, clip_bytes)

    def attach_clip(self, row_id: int, clip_bytes: bytes) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("UPDATE pending_events SET clip_bytes=?, state=? WHERE id=? AND state=?",
                               (clip_bytes or None, READY, row_id, RECORDING))
            done = cur.rowcount == 1
        self._enforce_cap()
        return done

    def _enforce_cap(self) -> None:
        """Keep the queue under max_queue_bytes: drop the oldest clips, then the oldest snapshots.

        The event itself (its metadata) is never dropped, so the alert still reaches the owner.
        """
        with self._lock, self._connect() as conn:
            total = conn.execute(
                "SELECT COALESCE(SUM(LENGTH(snapshot_bytes)),0) + COALESCE(SUM(LENGTH(clip_bytes)),0) FROM pending_events"
            ).fetchone()[0]
            if total <= self.max_queue_bytes:
                return
            for column, counter, note in (("clip_bytes", "clips_dropped", "clip_dropped"),
                                          ("snapshot_bytes", "snapshots_dropped", "snapshot_dropped")):
                rows = conn.execute(
                    f"SELECT id, payload_json, LENGTH({column}) FROM pending_events WHERE {column} IS NOT NULL "
                    "AND state=? ORDER BY id ASC", (READY,)
                ).fetchall()
                for row_id, raw, size in rows:
                    if total <= self.max_queue_bytes:
                        return
                    payload = json.loads(raw)
                    payload.setdefault("meta_json", {})[note] = "agent queue was full while the server was unreachable"
                    conn.execute(f"UPDATE pending_events SET {column}=NULL, payload_json=? WHERE id=?",
                                 (json.dumps(payload), row_id))
                    self._bump(conn, counter)
                    total -= int(size or 0)

    # -- reading and upload results ------------------------------------------------------------
    def peek_all(self, limit: int = 20, now: Optional[float] = None) -> list[tuple[int, dict[str, Any], bytes, bytes]]:
        """Ready rows whose retry time has come, oldest first."""
        when = time.time() if now is None else now
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, payload_json, snapshot_bytes, clip_bytes FROM pending_events "
                "WHERE state=? AND next_try_at<=? ORDER BY id ASC LIMIT ?",
                (READY, when, limit),
            ).fetchall()
        return [(r[0], json.loads(r[1]), r[2] or b"", r[3] or b"") for r in rows]

    def delete(self, row_id: int) -> None:
        """The server acknowledged this event."""
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM pending_events WHERE id = ?", (row_id,))

    def mark_retry(self, row_id: int, error: str, now: Optional[float] = None) -> float:
        """Network error or server error: try this row again later. Returns the delay used."""
        when = time.time() if now is None else now
        with self._lock, self._connect() as conn:
            attempts = conn.execute("SELECT attempts FROM pending_events WHERE id=?", (row_id,)).fetchone()
            if attempts is None:
                return 0.0
            delay = retry_delay(int(attempts[0]) + 1)
            conn.execute("UPDATE pending_events SET attempts=attempts+1, next_try_at=?, last_error=? WHERE id=?",
                         (when + delay, error[:200], row_id))
        return delay

    def drop_clip(self, row_id: int, reason: str) -> None:
        """The server refused the upload as too large: send the event again without its clip."""
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT payload_json FROM pending_events WHERE id=?", (row_id,)).fetchone()
            if row is None:
                return
            payload = json.loads(row[0])
            payload.setdefault("meta_json", {})["clip_dropped"] = reason
            conn.execute("UPDATE pending_events SET clip_bytes=NULL, payload_json=? WHERE id=?",
                         (json.dumps(payload), row_id))
            self._bump(conn, "clips_dropped")

    def reject(self, row_id: int, status_code: int, error: str) -> None:
        """The server refused this event for good (bad data, camera removed): keep a record, stop retrying."""
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT seq, payload_json FROM pending_events WHERE id=?", (row_id,)).fetchone()
            if row is None:
                return
            conn.execute("INSERT INTO rejected_events (seq, payload_json, status_code, error, rejected_at) VALUES (?, ?, ?, ?, ?)",
                         (row[0], row[1], int(status_code), error[:300], time.time()))
            conn.execute("DELETE FROM pending_events WHERE id=?", (row_id,))

    def stats(self, now: Optional[float] = None) -> dict[str, Any]:
        """Delivery report sent with every heartbeat."""
        when = time.time() if now is None else now
        with self._connect() as conn:
            pending = [int(r[0]) for r in conn.execute("SELECT seq FROM pending_events WHERE seq IS NOT NULL")]
            rejected = [int(r[0]) for r in conn.execute("SELECT seq FROM rejected_events WHERE seq IS NOT NULL")]
            oldest = conn.execute("SELECT MIN(created_at) FROM pending_events").fetchone()[0]
            size = conn.execute(
                "SELECT COALESCE(SUM(LENGTH(snapshot_bytes)),0) + COALESCE(SUM(LENGTH(clip_bytes)),0) FROM pending_events"
            ).fetchone()[0]
            unsequenced = conn.execute("SELECT COUNT(*) FROM pending_events WHERE seq IS NULL").fetchone()[0]
            out = {
                "ledger": self._ledger_id_conn(conn),
                "last_seq": self._counter(conn, "last_seq"),
                "pending": len(pending) + int(unsequenced),
                "pending_ranges": compress_ranges(pending),
                "rejected_ranges": compress_ranges(rejected),
                "rejected_total": len(rejected),
                "clips_dropped": self._counter(conn, "clips_dropped"),
                "snapshots_dropped": self._counter(conn, "snapshots_dropped"),
                "queue_bytes": int(size),
            }
        if oldest:
            try:
                from datetime import datetime, timezone
                created = datetime.strptime(oldest, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
                out["oldest_pending_s"] = round(max(0.0, when - created), 1)
            except ValueError:
                pass
        return out
