"""Plain data shared by every layer."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path


class Visibility(StrEnum):
    """Who can see a post. Ordered from most to least public."""

    PUBLIC = "public"
    UNLISTED = "unlisted"
    PRIVATE = "private"


class Sound(StrEnum):
    """What happens to the video's own audio. `keep` means the person declares they hold the rights."""

    KEEP = "keep"
    MUTE = "mute"


type Checkpoint = Mapping[str, str | int]
"""What an adapter saves after a durable step (a session URI, a container id, an offset), to resume later."""


@dataclass(frozen=True)
class MediaInfo:
    """What a video file is."""

    duration_s: float
    width: int
    height: int
    size_bytes: int
    has_audio: bool
    fps: float = 0.0

    @property
    def is_vertical(self) -> bool:
        return self.height > self.width


@dataclass(frozen=True)
class Limits:
    """A platform's hard limits. None means the platform sets none that we know of."""

    min_duration_s: float | None = None
    max_duration_s: float | None = None
    max_bytes: int | None = None
    title_max: int | None = None
    text_max: int | None = None
    title_required: bool = False


@dataclass(frozen=True)
class ScheduleWindow:
    """How far ahead the platform's own API accepts a scheduled time."""

    min_ahead: timedelta
    max_ahead: timedelta


@dataclass(frozen=True)
class Capabilities:
    """What a platform can do with this person's app, said plainly on the review screen and by `doctor`."""

    visibilities: frozenset[Visibility]
    native_schedule: ScheduleWindow | None
    readback_fields: frozenset[str]
    limits: Limits
    notes: tuple[str, ...] = ()
    options: frozenset[str] = frozenset()  # the option names the adapter reads; any other is refused
    sends: frozenset[str] = frozenset({"text"})  # the draft fields that reach the platform


@dataclass(frozen=True)
class Draft:
    """What one target will say. Every edit makes a new version."""

    version: int
    text: str
    title: str = ""
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class PublishRequest:
    """Everything an adapter needs to publish one target. It is exactly what the person approved."""

    target_id: int
    platform: str
    account_id: str
    file: Path
    file_sha256: str
    media: MediaInfo
    draft: Draft
    visibility: Visibility
    sound: Sound
    publish_at: datetime | None = None
    options: Mapping[str, str] = field(default_factory=dict)


class Label(str):
    """A declaration the network prints on the post itself, for everyone who sees it ("Promotional content",
    the AI-made label): the review makes it stand out, since it changes how the post looks. Still a plain string
    everywhere else."""

    __slots__ = ()


@dataclass(frozen=True)
class Problem:
    """Why a request cannot go out as it is."""

    field: str
    message: str


@dataclass(frozen=True)
class Published:
    """The post is live. `dropped` is what the platform says it left out of it (its text, say), in words for the
    person; empty when it took everything."""

    remote_id: str
    url: str | None = None
    dropped: str = ""


@dataclass(frozen=True)
class Processing:
    """The platform accepted the upload and is still working on it. Call `publish` again to poll."""

    detail: str = ""


@dataclass(frozen=True)
class Found:
    remote_id: str
    url: str | None = None


@dataclass(frozen=True)
class NotFound:
    pass


@dataclass(frozen=True)
class CannotTell:
    reason: str


type PublishResult = Published | Processing
type ReconcileResult = Found | NotFound | CannotTell


@dataclass(frozen=True)
class RemotePost:
    """A published post as the platform reports it. Fields the platform does not expose stay None."""

    remote_id: str
    url: str | None = None
    title: str | None = None
    text: str | None = None
    visibility: Visibility | None = None
    publish_at: datetime | None = None
    duration_s: float | None = None
