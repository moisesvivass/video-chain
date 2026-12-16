"""Rows as typed records, and the conversions both ways."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from ..domain.models import Checkpoint, Draft, MediaInfo, Sound, Visibility
from ..domain.states import State


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def parse_time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


@dataclass(frozen=True)
class PostRecord:
    id: int
    source_path: Path
    source_sha256: str
    media: MediaInfo
    notes: str
    created_at: datetime

    @classmethod
    def of(cls, row: sqlite3.Row) -> PostRecord:
        media = MediaInfo(
            duration_s=row["duration_s"],
            width=row["width"],
            height=row["height"],
            size_bytes=row["size_bytes"],
            has_audio=bool(row["has_audio"]),
            fps=row["fps"],
        )
        created = parse_time(row["created_at"])
        assert created is not None
        return cls(row["id"], Path(row["source_path"]), row["source_sha256"], media, row["notes"], created)


@dataclass(frozen=True)
class TargetRecord:
    id: int
    post_id: int
    platform: str
    account_id: str
    state: State
    visibility: Visibility
    sound: Sound
    publish_at: datetime | None
    options: dict[str, str]
    prepared_path: Path | None
    prepared_sha256: str | None
    remote_id: str | None
    remote_url: str | None
    paused_until: datetime | None
    last_error: str | None
    last_advice: str | None = None  # the next step for the person, in plain words, when one is known

    @classmethod
    def of(cls, row: sqlite3.Row) -> TargetRecord:
        return cls(
            id=row["id"],
            post_id=row["post_id"],
            platform=row["platform"],
            account_id=row["account_id"],
            state=State(row["state"]),
            visibility=Visibility(row["visibility"]),
            sound=Sound(row["sound"]),
            publish_at=parse_time(row["publish_at"]),
            options=json.loads(row["options_json"]),
            prepared_path=Path(row["prepared_path"]) if row["prepared_path"] else None,
            prepared_sha256=row["prepared_sha256"],
            remote_id=row["remote_id"],
            remote_url=row["remote_url"],
            paused_until=parse_time(row["paused_until"]),
            last_error=row["last_error"],
            last_advice=row["last_advice"],
        )


def draft_of(row: sqlite3.Row) -> Draft:
    return Draft(version=row["version"], text=row["text"], title=row["title"], tags=tuple(json.loads(row["tags_json"])))


@dataclass(frozen=True)
class IntentRecord:
    id: int
    target_id: int
    digest: str
    opened_at: datetime
    checkpoint: Checkpoint

    @classmethod
    def of(cls, row: sqlite3.Row) -> IntentRecord:
        opened = parse_time(row["opened_at"])
        assert opened is not None
        return cls(row["id"], row["target_id"], row["digest"], opened, json.loads(row["checkpoint_json"]))


@dataclass(frozen=True)
class EventRecord:
    id: int
    target_id: int | None
    at: datetime
    kind: str
    detail: dict[str, Any]

    @classmethod
    def of(cls, row: sqlite3.Row) -> EventRecord:
        at = parse_time(row["at"])
        assert at is not None
        return cls(row["id"], row["target_id"], at, row["kind"], json.loads(row["detail_json"]))
