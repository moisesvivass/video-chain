"""Phones paired to approve from (decision 0007). Only fingerprints are kept: a phone's key and a pairing code
are shown once and stored as their sha256, so the database alone opens nothing."""

from __future__ import annotations

import hashlib
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

from .db import Database
from .records import iso, parse_time

PAIRING_LASTS = timedelta(minutes=5)
WRONG_CODES = 5  # wrong codes before every open pairing is ended: a code cannot be guessed by trying
NAME_MAX = 40


class PairingRefused(ValueError):
    """The code is unknown, used, expired, or ended after too many wrong tries."""


@dataclass(frozen=True)
class Device:
    id: int
    name: str
    paired_at: datetime
    last_seen_at: datetime | None


def fingerprint(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


class DeviceRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    def start_pairing(self, now: datetime) -> str:
        """A one-time code, good for five minutes. Earlier codes still open are ended: one pairing at a time."""
        code = secrets.token_urlsafe(16)
        with self.db.tx() as conn:
            conn.execute("UPDATE pairings SET used_at = ? WHERE used_at IS NULL", (iso(now),))
            conn.execute(
                "INSERT INTO pairings (code_sha256, expires_at) VALUES (?, ?)",
                (fingerprint(code), iso(now + PAIRING_LASTS)),
            )
        return code

    def pairing_open(self, code: str, now: datetime) -> bool:
        """Whether this code can still pair a phone, without using it. A wrong one counts as a wrong try."""
        with self.db.tx() as conn:
            row = conn.execute(
                "SELECT expires_at FROM pairings WHERE code_sha256 = ? AND used_at IS NULL", (fingerprint(code),)
            ).fetchone()
            expires = parse_time(row["expires_at"]) if row else None
            if expires is not None and expires > now:
                return True
            self._wrong(conn, now)
        return False

    def pair(self, code: str, name: str, now: datetime) -> tuple[Device, str]:
        """Use the code once and return the new device with its key, which is shown only now."""
        name = " ".join(name.split())[:NAME_MAX] or "Phone"
        key = secrets.token_urlsafe(32)
        with self.db.tx() as conn:
            row = conn.execute(
                "SELECT * FROM pairings WHERE code_sha256 = ? AND used_at IS NULL", (fingerprint(code),)
            ).fetchone()
            expires = parse_time(row["expires_at"]) if row else None
            if row is not None and expires is not None and expires > now:
                conn.execute("UPDATE pairings SET used_at = ? WHERE code_sha256 = ?", (iso(now), row["code_sha256"]))
                cur = conn.execute(
                    "INSERT INTO devices (name, key_sha256, paired_at) VALUES (?, ?, ?)",
                    (name, fingerprint(key), iso(now)),
                )
                device_id = int(cur.lastrowid or 0)
            else:
                self._wrong(conn, now)  # committed with the transaction, then refused
                device_id = 0
        if not device_id:
            raise PairingRefused("this pairing code was already used or has run out: make a new one")
        return Device(device_id, name, now, None), key

    def device_for(self, key: str, now: datetime) -> Device | None:
        """The paired device this key belongs to, if it was not removed."""
        if not key:
            return None
        with self.db.tx() as conn:
            row = conn.execute(
                "SELECT * FROM devices WHERE key_sha256 = ? AND removed_at IS NULL", (fingerprint(key),)
            ).fetchone()
            if row is None:
                return None
            conn.execute("UPDATE devices SET last_seen_at = ? WHERE id = ?", (iso(now), row["id"]))
        return _device(row, last_seen=now)

    def paired(self) -> list[Device]:
        rows = self.db.conn.execute("SELECT * FROM devices WHERE removed_at IS NULL ORDER BY id")
        return [_device(row) for row in rows]

    def remove(self, device_id: int, now: datetime) -> bool:
        """End a device's key at once. False if there was no such paired device."""
        with self.db.tx() as conn:
            cur = conn.execute(
                "UPDATE devices SET removed_at = ? WHERE id = ? AND removed_at IS NULL", (iso(now), device_id)
            )
        return cur.rowcount == 1

    @staticmethod
    def _wrong(conn: sqlite3.Connection, now: datetime) -> None:
        """Count a wrong code against every open pairing; at the limit, end them all."""
        conn.execute("UPDATE pairings SET failures = failures + 1 WHERE used_at IS NULL")
        conn.execute("UPDATE pairings SET used_at = ? WHERE used_at IS NULL AND failures >= ?", (iso(now), WRONG_CODES))


def _device(row: sqlite3.Row, last_seen: datetime | None = None) -> Device:
    paired = parse_time(row["paired_at"])
    assert paired is not None
    return Device(row["id"], row["name"], paired, last_seen or parse_time(row["last_seen_at"]))
