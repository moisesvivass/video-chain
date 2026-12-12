"""The append-only event log."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any

from .db import Database
from .records import EventRecord, dumps, iso


def append(conn: sqlite3.Connection, target_id: int | None, at: datetime, kind: str, detail: dict[str, Any]) -> None:
    """Write one event inside the caller's transaction."""
    conn.execute(
        "INSERT INTO events (target_id, at, kind, detail_json) VALUES (?, ?, ?, ?)",
        (target_id, iso(at), kind, dumps(detail)),
    )


class EventLog:
    def __init__(self, db: Database) -> None:
        self.db = db

    def record(self, kind: str, at: datetime, detail: dict[str, Any]) -> None:
        """Write one event that belongs to no target, in its own transaction."""
        with self.db.tx() as conn:
            append(conn, None, at, kind, detail)

    def count(self, kind: str, since: datetime) -> int:
        """How many events of this kind happened since a time."""
        row = self.db.conn.execute(
            "SELECT COUNT(*) AS n FROM events WHERE kind = ? AND at >= ?", (kind, iso(since))
        ).fetchone()
        return int(row["n"])

    def last_id(self) -> int:
        """The number of the latest event, 0 with none. Events are numbered in the order they are written."""
        row = self.db.conn.execute("SELECT COALESCE(MAX(id), 0) AS n FROM events").fetchone()
        return int(row["n"])

    def for_target(self, target_id: int) -> list[EventRecord]:
        rows = self.db.conn.execute("SELECT * FROM events WHERE target_id = ? ORDER BY id", (target_id,))
        return [EventRecord.of(r) for r in rows]
