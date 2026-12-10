"""Compare what was approved with what the platform reports, field by field."""

from __future__ import annotations

from datetime import datetime, timedelta

from .models import PublishRequest, RemotePost

DURATION_TOLERANCE_S = 1.0
TIME_TOLERANCE = timedelta(minutes=1)


def plain(text: str) -> str:
    """Text with its whitespace collapsed: platforms trim and re-space captions."""
    return " ".join(text.split())


def compared(request: PublishRequest, post: RemotePost, fields: frozenset[str], now: datetime) -> list[str]:
    """The fields `differences` actually compares: read back, returned this time, and (visibility) not still
    scheduled ahead."""
    skipped = {"visibility"} if _scheduled_ahead(request, now) else set()
    if request.publish_at is None:  # nothing to compare the platform's time with
        skipped.add("publish_at")
    return sorted(f for f in fields - skipped if getattr(post, f, None) is not None)


def _scheduled_ahead(request: PublishRequest, now: datetime) -> bool:
    return request.publish_at is not None and request.publish_at > now


def differences(request: PublishRequest, post: RemotePost, fields: frozenset[str], now: datetime) -> list[str]:
    """What differs, in words. Only the fields the platform reads back, and only those it actually returned."""
    out: list[str] = []
    if "title" in fields and post.title is not None and plain(post.title) != plain(request.draft.title):
        out.append(f"title is {post.title!r}, approved {request.draft.title!r}")
    if "text" in fields and post.text is not None and plain(post.text) != plain(request.draft.text):
        out.append("text differs from the approved text")
    scheduled_ahead = _scheduled_ahead(request, now)
    if (
        "visibility" in fields
        and post.visibility is not None
        and not scheduled_ahead
        and post.visibility is not request.visibility
    ):
        out.append(f"visibility is {post.visibility.value}, approved {request.visibility.value}")
    if (
        "publish_at" in fields
        and request.publish_at is not None
        and post.publish_at is not None
        and abs(post.publish_at - request.publish_at) > TIME_TOLERANCE
    ):
        out.append(f"scheduled for {post.publish_at.isoformat()}, approved {request.publish_at.isoformat()}")
    if (
        "duration_s" in fields
        and post.duration_s is not None
        and abs(post.duration_s - request.media.duration_s) > DURATION_TOLERANCE_S
    ):
        out.append(f"duration is {post.duration_s:.1f} s, the file is {request.media.duration_s:.1f} s")
    return out
