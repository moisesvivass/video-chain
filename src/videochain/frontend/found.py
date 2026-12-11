"""Reading the post a person found on a network: its id, from the link they copy or the id itself."""

from __future__ import annotations

import re
from itertools import islice

from ..domain.errors import PlatformError
from ..domain.ports import SupportsCatalog
from ..services.context import Context
from .show import InputError

_ANY_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_IDS = {
    "youtube": re.compile(r"[A-Za-z0-9_-]{11}"),
    "instagram": re.compile(r"\d{6,64}"),
    "facebook": re.compile(r"\d{6,64}"),
    "tiktok": re.compile(r"\d{6,64}"),
}
_LINKS = {
    "youtube": (
        re.compile(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|live/)|youtu\.be/)([A-Za-z0-9_-]{11})"),
        "the video's YouTube link",
    ),
    "tiktok": (re.compile(r"tiktok\.com/@[^/]+/(?:video|photo)/(\d+)"), "the post's TikTok link"),
}
_REEL = re.compile(r"instagram\.com/(?:[^/?#]+/)?(?:reels?|p)/([A-Za-z0-9_-]+)")
LATEST = 200  # how many of the account's own posts are looked through for an Instagram link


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
    if not _IDS.get(platform, _ANY_ID).fullmatch(text):
        raise InputError(f"that is not the id or the link of a post on {platform}: copy the post's link")
    return text, None


def find_post(ctx: Context, target_id: int, text: str) -> tuple[str, str | None]:
    """Like `post_id`, for the two cases only the network or the chain can answer: an Instagram link does not
    carry the id, so the account's own posts are looked through; and a private TikTok post has no link, so an
    empty answer means the upload this chain made."""
    target = ctx.targets.get(target_id)
    if match := _REEL.search(text):
        platform = ctx.platform(target.platform)
        if target.platform != "instagram" or not isinstance(platform, SupportsCatalog):
            raise InputError(f"that is an Instagram link, and this post goes to {target.platform}")
        try:
            for post in islice(platform.list_own(target.account_id), LATEST):
                if post.url and (own := _REEL.search(post.url)) and own.group(1) == match.group(1):
                    return post.remote_id, post.url
        except PlatformError as err:
            raise InputError(f"could not look through the account's posts now: {err.reason}") from None
        raise InputError("that post is not among the latest on the connected Instagram account")
    if target.platform == "tiktok" and not text.strip():
        intent = ctx.targets.open_intent(target_id)
        if intent is not None and "publish_id" in intent.checkpoint:
            return str(intent.checkpoint["publish_id"]), None
    return post_id(target.platform, text)
