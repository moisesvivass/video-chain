"""The connection, transactions and the versioned schema."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

MIGRATIONS: tuple[str, ...] = (
    # 1: the first schema
    """
    CREATE TABLE posts (
        id            INTEGER PRIMARY KEY,
        source_path   TEXT NOT NULL,
        source_sha256 TEXT NOT NULL,
        duration_s    REAL NOT NULL,
        width         INTEGER NOT NULL,
        height        INTEGER NOT NULL,
        size_bytes    INTEGER NOT NULL,
        has_audio     INTEGER NOT NULL,
        fps           REAL NOT NULL,
        notes         TEXT NOT NULL DEFAULT '',
        created_at    TEXT NOT NULL
    );
    CREATE UNIQUE INDEX posts_by_hash ON posts(source_sha256);

    CREATE TABLE targets (
        id              INTEGER PRIMARY KEY,
        post_id         INTEGER NOT NULL REFERENCES posts(id),
        platform        TEXT NOT NULL,
        account_id      TEXT NOT NULL,
        state           TEXT NOT NULL,
        visibility      TEXT NOT NULL,
        sound           TEXT NOT NULL,
        publish_at      TEXT,
        options_json    TEXT NOT NULL DEFAULT '{}',
        prepared_path   TEXT,
        prepared_sha256 TEXT,
        remote_id       TEXT,
        remote_url      TEXT,
        paused_until    TEXT,
        last_error      TEXT,
        updated_at      TEXT NOT NULL,
        UNIQUE (post_id, platform, account_id)
    );

    CREATE TABLE drafts (
        target_id  INTEGER NOT NULL REFERENCES targets(id),
        version    INTEGER NOT NULL,
        title      TEXT NOT NULL,
        text       TEXT NOT NULL,
        tags_json  TEXT NOT NULL,
        author     TEXT NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (target_id, version)
    );

    CREATE TABLE approvals (
        id          INTEGER PRIMARY KEY,
        target_id   INTEGER NOT NULL REFERENCES targets(id),
        digest      TEXT NOT NULL,
        approved_at TEXT NOT NULL,
        voided_at   TEXT
    );

    CREATE TABLE intents (
        id              INTEGER PRIMARY KEY,
        target_id       INTEGER NOT NULL REFERENCES targets(id),
        digest          TEXT NOT NULL,
        opened_at       TEXT NOT NULL,
        checkpoint_json TEXT NOT NULL DEFAULT '{}',
        released_at     TEXT,
        release_reason  TEXT
    );
    -- Rule 1: at most one open intent per target, whatever the code above does.
    CREATE UNIQUE INDEX one_open_intent ON intents(target_id) WHERE released_at IS NULL;

    CREATE TABLE events (
        id          INTEGER PRIMARY KEY,
        target_id   INTEGER REFERENCES targets(id),
        at          TEXT NOT NULL,
        kind        TEXT NOT NULL,
        detail_json TEXT NOT NULL DEFAULT '{}'
    );
    -- Rule 7: the event log is append-only.
    CREATE TRIGGER events_no_update BEFORE UPDATE ON events
        BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
    CREATE TRIGGER events_no_delete BEFORE DELETE ON events
        BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
    """,
    # 2: what the person can do about the last error, in plain words, beside the platform's own
    """
    ALTER TABLE targets ADD COLUMN last_advice TEXT;
    """,
    # 3: phones paired to approve from (decision 0007), and which way each approval came
    """
    CREATE TABLE devices (
        id           INTEGER PRIMARY KEY,
        name         TEXT NOT NULL,
        key_sha256   TEXT NOT NULL UNIQUE,
        paired_at    TEXT NOT NULL,
        last_seen_at TEXT,
        removed_at   TEXT
    );

    CREATE TABLE pairings (
        code_sha256 TEXT PRIMARY KEY,
        expires_at  TEXT NOT NULL,
        used_at     TEXT,
        failures    INTEGER NOT NULL DEFAULT 0
    );

    ALTER TABLE approvals ADD COLUMN via TEXT NOT NULL DEFAULT '';
    """,
)


class NotFound(LookupError):
    """No row with that id."""


class Database:
    """One SQLite file. Use `tx()` for every write; reads may use `conn` directly."""

    def __init__(self, path: Path | str) -> None:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA busy_timeout = 5000")
        if path != ":memory:":
            self.conn.execute("PRAGMA journal_mode = WAL")
        self._migrate()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """A write transaction. It takes the write lock up front, so two runners never interleave."""
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield self.conn
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        self.conn.execute("COMMIT")

    @property
    def version(self) -> int:
        row = self.conn.execute("PRAGMA user_version").fetchone()
        return int(row[0])

    def _migrate(self) -> None:
        for number, script in enumerate(MIGRATIONS[self.version :], start=self.version + 1):
            with self.tx() as conn:
                for statement in _statements(script):
                    conn.execute(statement)
                conn.execute(f"PRAGMA user_version = {number:d}")

    def close(self) -> None:
        self.conn.close()


def _statements(script: str) -> list[str]:
    """Split a migration into statements, keeping trigger bodies whole."""
    out, buf = [], []
    for line in script.splitlines():
        if line.strip().startswith("--") or not line.strip():
            continue
        buf.append(line)
        joined = "\n".join(buf)
        if joined.rstrip().endswith(";") and sqlite3.complete_statement(joined):
            out.append(joined)
            buf = []
    return out
