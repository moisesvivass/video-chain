"""Reading the post a person found on a network: its id, from the link they copy or the id itself."""

from __future__ import annotations

import re

from .show import InputError

_ID = re.compile(r"^[A-Za-z0-9_-]{6,64}$")
_LINKS = {
    "youtube": (
        re.compile(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|live/)|youtu\.be/)([A-Za-z0-9_-]{11})"),
        "the video's YouTube link",
    ),
    "tiktok": (re.compile(r"tiktok\.com/@[^/]+/(?:video|photo)/(\d+)"), "the post's TikTok link"),
}


def post_id(platform: str, text: str) -> tuple[str, str | None]:
    """(the post's id, its link if one was given). Raises InputError in words for the person."""
    text = text.strip()
    if not text:
        raise InputError("paste the post's link, or its id, so video-chain can check it")
    if "://" in text or "." in text:
        pattern, what = _LINKS.get(platform, (None, "the post's numeric media id"))
        match = pattern.search(text) if pattern else None
        if match is None:
            raise InputError(f"that link does not show the post's id: paste {what}")
        return match.group(1), text if text.startswith("https://") else None
    if not _ID.match(text):
        raise InputError("that does not look like a post's id or link")
    return text, None
