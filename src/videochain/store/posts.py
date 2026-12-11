"""Posts: one finished video each."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from ..domain.models import MediaInfo
from .db import Database, NotFound
from .events import append
from .records import PostRecord, iso


class PostRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, source: Path, sha256: str, media: MediaInfo, notes: str, now: datetime) -> PostRecord:
        with self.db.tx() as conn:
            cur = conn.execute(
                "INSERT INTO posts (source_path, source_sha256, duration_s, width, height, size_bytes, has_audio,"
                " fps, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    str(source),
                    sha256,
                    media.duration_s,
                    media.width,
                    media.height,
                    media.size_bytes,
                    int(media.has_audio),
                    media.fps,
                    notes,
                    iso(now),
                ),
            )
            post_id = int(cur.lastrowid or 0)
            append(conn, None, now, "post_added", {"post_id": post_id, "source": source.name})
        return self.get(post_id)

    def get(self, post_id: int) -> PostRecord:
        row = self.db.conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
        if row is None:
            raise NotFound(f"no post {post_id}")
        return PostRecord.of(row)

    def move(self, post_id: int, source: Path, now: datetime) -> PostRecord:
        """The same file, found in another place."""
        with self.db.tx() as conn:
            conn.execute("UPDATE posts SET source_path = ? WHERE id = ?", (str(source), post_id))
            append(conn, None, now, "post_moved", {"post_id": post_id, "source": source.name})
        return self.get(post_id)

    def set_notes(self, post_id: int, notes: str) -> PostRecord:
        with self.db.tx() as conn:
            conn.execute("UPDATE posts SET notes = ? WHERE id = ?", (notes, post_id))
        return self.get(post_id)

    def by_hash(self, sha256: str) -> PostRecord | None:
        row = self.db.conn.execute("SELECT * FROM posts WHERE source_sha256 = ?", (sha256,)).fetchone()
        return PostRecord.of(row) if row else None

    def all(self) -> list[PostRecord]:
        return [PostRecord.of(r) for r in self.db.conn.execute("SELECT * FROM posts ORDER BY id DESC")]
