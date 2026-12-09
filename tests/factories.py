"""Small builders shared by the tests."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from videochain.domain.models import Draft, MediaInfo, PublishRequest, Sound, Visibility

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def media(**changes: Any) -> MediaInfo:
    base = MediaInfo(duration_s=30.0, width=1080, height=1920, size_bytes=10_000_000, has_audio=True, fps=30.0)
    return replace(base, **changes)


def request(**changes: Any) -> PublishRequest:
    base = PublishRequest(
        target_id=1,
        platform="local",
        account_id="acct-1",
        file=Path("video.mp4"),
        file_sha256="a" * 64,
        media=media(),
        draft=Draft(version=1, text="A caption", title="A title", tags=("one", "two")),
        visibility=Visibility.PRIVATE,
        sound=Sound.KEEP,
    )
    return replace(base, **changes)


# A YouTube table for a settings file, with a made-up client ID.
YOUTUBE_SETTINGS = (
    '[platforms.youtube]\nenabled = true\naccount = "me"\nclient_id = "1234-abc.apps.googleusercontent.com"\n'
)
