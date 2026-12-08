"""Checks every adapter shares, before any network call."""

from __future__ import annotations

from datetime import datetime

from .models import Capabilities, Problem, PublishRequest


def check(request: PublishRequest, caps: Capabilities, now: datetime) -> list[Problem]:
    """What would stop this request on this platform, from its declared capabilities alone."""
    out: list[Problem] = []
    limits, media, draft = caps.limits, request.media, request.draft

    if request.visibility not in caps.visibilities:
        allowed = ", ".join(sorted(v.value for v in caps.visibilities))
        out.append(Problem("visibility", f"{request.visibility.value} is not available here (only: {allowed})"))
    if limits.min_duration_s is not None and media.duration_s < limits.min_duration_s:
        out.append(Problem("duration", f"{media.duration_s:.1f} s is shorter than {limits.min_duration_s:g} s"))
    if limits.max_duration_s is not None and media.duration_s > limits.max_duration_s:
        out.append(Problem("duration", f"{media.duration_s:.1f} s is longer than {limits.max_duration_s:g} s"))
    if limits.max_bytes is not None and media.size_bytes > limits.max_bytes:
        out.append(Problem("file", f"{media.size_bytes} bytes is over the {limits.max_bytes} byte limit"))
    if limits.title_required and not draft.title.strip():
        out.append(Problem("title", "a title is required"))
    if limits.title_max is not None and len(draft.title) > limits.title_max:
        out.append(Problem("title", f"{len(draft.title)} characters, the limit is {limits.title_max}"))
    if limits.text_max is not None and len(draft.text) > limits.text_max:
        out.append(Problem("text", f"{len(draft.text)} characters, the limit is {limits.text_max}"))

    if request.publish_at is not None:
        if request.publish_at.tzinfo is None:
            out.append(Problem("publish_at", "the scheduled time has no timezone"))
        elif request.publish_at <= now:
            out.append(Problem("publish_at", "the scheduled time is in the past"))
        elif (window := caps.native_schedule) is not None:
            ahead = request.publish_at - now
            if not window.min_ahead <= ahead <= window.max_ahead:
                out.append(
                    Problem(
                        "publish_at",
                        f"the platform only schedules between {window.min_ahead} and {window.max_ahead} ahead",
                    )
                )
    return out
