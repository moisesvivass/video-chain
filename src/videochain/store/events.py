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

    def for_target(self, target_id: int) -> list[EventRecord]:
        rows = self.db.conn.execute("SELECT * FROM events WHERE target_id = ? ORDER BY id", (target_id,))
        return [EventRecord.of(r) for r in rows]
