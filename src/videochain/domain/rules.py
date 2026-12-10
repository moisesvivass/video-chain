"""Checks every adapter shares, before any network call."""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Mapping
from datetime import datetime

from .models import Capabilities, Problem, PublishRequest, Visibility


def unknown_options(options: Mapping[str, str], caps: Capabilities) -> list[Problem]:
    """Options the platform does not read. A typo would otherwise be ignored and the post go out wrong."""
    known = ", ".join(sorted(caps.options)) or "none"
    return [
        Problem("options", f"there is no option {key!r} here (known: {known})")
        for key in sorted(set(options) - caps.options)
    ]


def unavailable_visibility(visibility: Visibility, caps: Capabilities) -> list[Problem]:
    """A visibility the platform does not offer, such as private on Instagram."""
    if visibility in caps.visibilities:
        return []
    allowed = ", ".join(sorted(v.value for v in caps.visibilities))
    return [Problem("visibility", f"{visibility.value} is not available here (only: {allowed})")]


# Control and format characters, and line or paragraph separators, can move the cursor, start a line, reorder
# text or hide a character: on the review screen they could fake or hide what goes out. The joiners stay, as
# emoji sequences need them.
HIDDEN_CATEGORIES = frozenset({"Cc", "Cf", "Zl", "Zp"})
JOINERS = frozenset("\u200c\u200d")


def hidden(value: str, allow: str = "") -> bool:
    """Whether the value holds a character the person cannot see, other than those allowed."""
    return any(unicodedata.category(c) in HIDDEN_CATEGORIES and c not in JOINERS and c not in allow for c in value)


def hidden_characters(title: str, text: str, tags: Iterable[str], options: Mapping[str, str]) -> list[Problem]:
    """What the person reads before approving must be exactly what goes out: the text keeps its line breaks
    and tabs, and nothing else may hide a character or start a new line."""
    fields = (
        ("title", [title], ""),
        ("text", [text], "\n\t"),
        ("tags", list(tags), ""),
        ("options", [*options, *options.values()], ""),
    )
    return [
        Problem(name, "it has a line break or a hidden character")
        for name, values, allow in fields
        if any(hidden(v, allow) for v in values)
    ]


YES_NO = {"true": True, "false": False}


def not_yes_no(options: Mapping[str, str], keys: Iterable[str]) -> list[Problem]:
    """Options that must be `true` or `false` and are something else."""
    return [
        Problem(key, f"must be true or false, not {options[key]!r}")
        for key in keys
        if key in options and options[key] not in YES_NO
    ]


def most_private(caps: Capabilities) -> Visibility:
    """The most private visibility the platform offers: what a post gets when the person does not choose.
    Relies on `Visibility` being declared from most to least public."""
    return next(v for v in reversed(Visibility) if v in caps.visibilities)


def check(request: PublishRequest, caps: Capabilities, now: datetime) -> list[Problem]:
    """What would stop this request on this platform, from its declared capabilities alone."""
    out: list[Problem] = []
    limits, media, draft = caps.limits, request.media, request.draft

    out.extend(unknown_options(request.options, caps))
    out.extend(hidden_characters(draft.title, draft.text, draft.tags, request.options))
    out.extend(unavailable_visibility(request.visibility, caps))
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
