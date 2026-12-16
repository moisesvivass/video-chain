"""Targets: one post on one platform and account, with its drafts, approvals and upload intents.

Every state change goes through `apply` (or a method that calls it), which runs the domain state machine and
writes the new state, its side rows and its event in one transaction."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from ..domain.models import Checkpoint, Draft, Sound, Visibility
from ..domain.states import EDITABLE, OPENS_INTENT, RELEASES_INTENT, VOIDS_APPROVAL, Event, State, transition
from .db import Database, NotFound
from .events import append
from .records import IntentRecord, TargetRecord, draft_of, dumps, iso


class NotEditable(ValueError):
    pass


_UNSET: Any = object()

# The only column names a statement here is ever built from (see REVIEW.md on generated SQL).
_COLUMNS = frozenset(
    {
        "state",
        "updated_at",
        "remote_id",
        "remote_url",
        "paused_until",
        "last_error",
        "last_advice",
        "visibility",
        "sound",
        "publish_at",
        "options_json",
        "prepared_path",
        "prepared_sha256",
    }
)


@dataclass(frozen=True)
class Outcome:
    """Optional fields an event writes on the target row."""

    remote_id: str | None = None
    remote_url: str | None = None
    paused_until: datetime | None = None
    error: str | None = None
    advice: str | None = None  # what the person can do about `error`, in plain words
    release_reason: str | None = None


@dataclass(frozen=True)
class Step:
    """One event for `TargetRepo.apply_both`, with what it writes."""

    event: Event
    outcome: Outcome = field(default_factory=Outcome)
    detail: Mapping[str, Any] = field(default_factory=dict)


class TargetRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    # --- reads

    def get(self, target_id: int) -> TargetRecord:
        row = self.db.conn.execute("SELECT * FROM targets WHERE id = ?", (target_id,)).fetchone()
        if row is None:
            raise NotFound(f"no target {target_id}")
        return TargetRecord.of(row)

    def for_post(self, post_id: int) -> list[TargetRecord]:
        rows = self.db.conn.execute("SELECT * FROM targets WHERE post_id = ? ORDER BY id", (post_id,))
        return [TargetRecord.of(r) for r in rows]

    def in_states(self, *states: State) -> list[TargetRecord]:
        marks = ", ".join("?" for _ in states)
        rows = self.db.conn.execute(f"SELECT * FROM targets WHERE state IN ({marks}) ORDER BY id", [*states])  # noqa: S608
        return [TargetRecord.of(r) for r in rows]

    def draft(self, target_id: int) -> Draft | None:
        row = self.db.conn.execute(
            "SELECT * FROM drafts WHERE target_id = ? ORDER BY version DESC LIMIT 1", (target_id,)
        ).fetchone()
        return draft_of(row) if row else None

    def approved_at(self, target_id: int) -> datetime | None:
        """When the standing approval was given, or None."""
        row = self.db.conn.execute(
            "SELECT approved_at FROM approvals WHERE target_id = ? AND voided_at IS NULL ORDER BY id DESC LIMIT 1",
            (target_id,),
        ).fetchone()
        return datetime.fromisoformat(row["approved_at"]) if row else None

    def approved_digest(self, target_id: int) -> str | None:
        row = self.db.conn.execute(
            "SELECT digest FROM approvals WHERE target_id = ? AND voided_at IS NULL ORDER BY id DESC LIMIT 1",
            (target_id,),
        ).fetchone()
        return str(row["digest"]) if row else None

    def open_intent(self, target_id: int) -> IntentRecord | None:
        row = self.db.conn.execute(
            "SELECT * FROM intents WHERE target_id = ? AND released_at IS NULL", (target_id,)
        ).fetchone()
        return IntentRecord.of(row) if row else None

    # --- writes

    def create(
        self,
        post_id: int,
        platform: str,
        account_id: str,
        visibility: Visibility,
        sound: Sound,
        now: datetime,
        publish_at: datetime | None = None,
        options: Mapping[str, str] | None = None,
    ) -> TargetRecord:
        with self.db.tx() as conn:
            cur = conn.execute(
                "INSERT INTO targets (post_id, platform, account_id, state, visibility, sound, publish_at,"
                " options_json, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    post_id,
                    platform,
                    account_id,
                    State.NEW,
                    visibility,
                    sound,
                    iso(publish_at),
                    dumps(dict(options or {})),
                    iso(now),
                ),
            )
            target_id = int(cur.lastrowid or 0)
            append(conn, target_id, now, "created", {"platform": platform, "account_id": account_id})
        return self.get(target_id)

    def write_draft(
        self, target_id: int, *, text: str, title: str, tags: tuple[str, ...], author: str, now: datetime
    ) -> Draft:
        """A new draft version. On an approved target this voids the approval. Windows line ends become plain
        ones: a lone carriage return could overwrite a line on the review screen, so the checks refuse it."""
        text = text.replace("\r\n", "\n")
        with self.db.tx() as conn:
            target = self._row(conn, target_id)
            event = Event.DRAFT if target.state is State.NEW else self._edit_event(target)
            row = conn.execute("SELECT MAX(version) AS v FROM drafts WHERE target_id = ?", (target_id,)).fetchone()
            version = int(row["v"] or 0) + 1
            conn.execute(
                "INSERT INTO drafts (target_id, version, title, text, tags_json, author, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (target_id, version, title, text, dumps(list(tags)), author, iso(now)),
            )
            self._apply(conn, target, event, now, {"draft_version": version, "author": author})
        return Draft(version=version, text=text, title=title, tags=tags)

    def change_settings(
        self,
        target_id: int,
        now: datetime,
        *,
        visibility: Visibility | None = None,
        sound: Sound | None = None,
        publish_at: datetime | None = _UNSET,
        options: Mapping[str, str] | None = None,
    ) -> TargetRecord:
        """Change what is published besides the text. Voids any approval."""
        changes: dict[str, Any] = {}
        if visibility is not None:
            changes["visibility"] = visibility.value
        if sound is not None:
            changes["sound"] = sound.value
        if publish_at is not _UNSET:
            changes["publish_at"] = iso(publish_at)
        if options is not None:
            changes["options_json"] = dumps(dict(options))
        if not changes:
            return self.get(target_id)
        with self.db.tx() as conn:
            target = self._row(conn, target_id)
            event = self._edit_event(target)
            self._set(conn, target_id, changes)
            self._apply(conn, target, event, now, {"changed": sorted(changes)})
        return self.get(target_id)

    def reopen(
        self,
        target_id: int,
        now: datetime,
        visibility: Visibility,
        sound: Sound,
        publish_at: datetime | None,
        options: Mapping[str, str],
    ) -> None:
        """Start a cancelled target over with these settings, as if it were new: it was never sent."""
        with self.db.tx() as conn:
            self._apply(conn, self._row(conn, target_id), Event.REOPEN, now, {})
            changes = {
                "visibility": visibility.value,
                "sound": sound.value,
                "publish_at": iso(publish_at),
                "options_json": dumps(dict(options)),
                "prepared_path": None,
                "prepared_sha256": None,
            }
            self._set(conn, target_id, changes)

    def set_prepared(self, target_id: int, path: Path, sha256: str, now: datetime) -> None:
        """Record the file prepared for this platform. A different file after approval voids it."""
        with self.db.tx() as conn:
            target = self._row(conn, target_id)
            if target.prepared_sha256 == sha256:
                return
            if target.state not in (State.NEW, *EDITABLE):
                raise NotEditable(f"target {target_id} is {target.state.value}: its file can no longer change")
            self._set(conn, target_id, {"prepared_path": str(path), "prepared_sha256": sha256})
            if target.state in (State.APPROVED, State.QUEUED):
                self._apply(conn, target, Event.EDIT, now, {"changed": ["prepared_file"]})
            else:
                append(conn, target_id, now, "prepared", {"sha256": sha256})

    def approve(self, target_id: int, digest: str, now: datetime, via: str = "") -> None:
        """`via` says where the person gave their yes (the page, a card, the terminal, a paired phone)."""
        with self.db.tx() as conn:
            target = self._row(conn, target_id)
            conn.execute(
                "INSERT INTO approvals (target_id, digest, approved_at, via) VALUES (?, ?, ?, ?)",
                (target_id, digest, iso(now), via),
            )
            self._apply(conn, target, Event.APPROVE, now, {"digest": digest, **({"via": via} if via else {})})

    def save_checkpoint(self, target_id: int, checkpoint: Checkpoint, now: datetime) -> None:
        """Store an adapter's progress on the open intent, at once."""
        with self.db.tx() as conn:
            cur = conn.execute(
                "UPDATE intents SET checkpoint_json = ? WHERE target_id = ? AND released_at IS NULL",
                (dumps(dict(checkpoint)), target_id),
            )
            if cur.rowcount != 1:
                raise LookupError(f"target {target_id} has no open upload intent")
            append(conn, target_id, now, "checkpoint", {"keys": sorted(checkpoint)})

    def apply(
        self,
        target_id: int,
        event: Event,
        now: datetime,
        *,
        digest: str | None = None,
        outcome: Outcome | None = None,
        detail: Mapping[str, Any] | None = None,
    ) -> TargetRecord:
        """Move a target through the state machine, with the rows the event implies, in one transaction."""
        with self.db.tx() as conn:
            target = self._row(conn, target_id)
            if event in OPENS_INTENT:
                if digest is None:
                    raise ValueError("an upload intent needs the approved digest")
                conn.execute(
                    "INSERT INTO intents (target_id, digest, opened_at) VALUES (?, ?, ?)", (target_id, digest, iso(now))
                )
            self._apply(conn, target, event, now, dict(detail or {}), outcome or Outcome())
        return self.get(target_id)

    def apply_both(self, target_id: int, now: datetime, first: Step, then: Step) -> TargetRecord:
        """Two events that must land together or not at all, such as a post the platform published and, by its
        own word, cut: a crash between them must not leave it looking whole. Neither may open an intent."""
        if {first.event, then.event} & OPENS_INTENT:
            raise ValueError("apply_both cannot open an upload intent")
        with self.db.tx() as conn:
            for step in (first, then):
                self._apply(conn, self._row(conn, target_id), step.event, now, dict(step.detail), step.outcome)
        return self.get(target_id)

    # --- internals

    def _row(self, conn: sqlite3.Connection, target_id: int) -> TargetRecord:
        row = conn.execute("SELECT * FROM targets WHERE id = ?", (target_id,)).fetchone()
        if row is None:
            raise NotFound(f"no target {target_id}")
        return TargetRecord.of(row)

    @staticmethod
    def _edit_event(target: TargetRecord) -> Event:
        if target.state not in EDITABLE:
            raise NotEditable(f"target {target.id} is {target.state.value}: it can no longer be changed")
        return Event.EDIT

    @staticmethod
    def _set(conn: sqlite3.Connection, target_id: int, changes: Mapping[str, Any]) -> None:
        if unknown := set(changes) - _COLUMNS:
            raise ValueError(f"not a writable target column: {sorted(unknown)}")
        columns = ", ".join(f"{name} = ?" for name in changes)  # names from _COLUMNS only; values are bound
        conn.execute(f"UPDATE targets SET {columns} WHERE id = ?", [*changes.values(), target_id])  # noqa: S608

    def _apply(
        self,
        conn: sqlite3.Connection,
        target: TargetRecord,
        event: Event,
        now: datetime,
        detail: dict[str, Any],
        outcome: Outcome = Outcome(),
    ) -> None:
        new_state = transition(target.state, event)
        if (
            event is Event.CANCEL
            and conn.execute(
                "SELECT 1 FROM intents WHERE target_id = ? AND released_at IS NULL AND checkpoint_json <> '{}'",
                (target.id,),
            ).fetchone()
        ):  # checked here, in the transaction: another run may have sent something a moment ago
            raise NotEditable(f"part of target {target.id} was already sent: it cannot just be cancelled")
        changes: dict[str, Any] = {"state": new_state.value, "updated_at": iso(now)}
        if outcome.remote_id is not None:
            changes["remote_id"] = outcome.remote_id
        if outcome.remote_url is not None:
            changes["remote_url"] = outcome.remote_url
        changes["paused_until"] = iso(outcome.paused_until) if event is Event.PAUSE else None
        changes["last_error"] = outcome.error
        changes["last_advice"] = outcome.advice
        self._set(conn, target.id, changes)

        if event in RELEASES_INTENT:
            conn.execute(
                "UPDATE intents SET released_at = ?, release_reason = ? WHERE target_id = ? AND released_at IS NULL",
                (iso(now), outcome.release_reason or event.value, target.id),
            )
        if event in VOIDS_APPROVAL:
            conn.execute(
                "UPDATE approvals SET voided_at = ? WHERE target_id = ? AND voided_at IS NULL", (iso(now), target.id)
            )
        if outcome.error:
            detail["error"] = outcome.error
        append(conn, target.id, now, event.value, {"from": target.state.value, "to": new_state.value, **detail})
