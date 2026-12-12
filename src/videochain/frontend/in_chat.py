"""What the screens inside the chat show (MCP Apps): a card with a video's post on each network, and a dashboard
of every post. Plain data, worked out here so the view in the chat only draws it and decides nothing.

Nothing here approves anything. The card is a preview; the approval stays on the approval page or card, where
only the person answers (decision 0006)."""

from __future__ import annotations

import base64
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from ..config.settings import Settings
from ..domain.models import Sound, Visibility
from ..domain.states import State
from ..media.frames import frames
from ..services.context import Context
from ..store.records import TargetRecord
from .calls import state_label
from .known import KNOWN
from .screen import IN_APP_WHO, NETWORKS, WHO, Screen, is_draft, review_screen, spoken_time
from .show import shown

Group = Literal["needs", "going", "posted", "stopped"]

NEEDS = frozenset({State.DRAFTED, State.PAUSED, State.UNCERTAIN, State.MISMATCH, State.FAILED})
GOING = frozenset({State.NEW, State.APPROVED, State.QUEUED, State.PUBLISHING, State.PROCESSING})
POSTED = frozenset({State.PUBLISHED, State.VERIFIED})

# What each state means for the person, in the words of the approval page. A state not here shows its label.
SAID = {
    State.NEW: "Being written",
    State.DRAFTED: "Waiting for your approval",
    State.APPROVED: "Approved, about to go out",
    State.QUEUED: "Approved, goes out at its time",
    State.PUBLISHING: "Uploading",
    State.PROCESSING: "The network is getting it ready",
    State.PAUSED: "Paused: ask in the chat",
    State.UNCERTAIN: "Not sure it got there: ask in the chat",
    State.MISMATCH: "Posted, but not exactly as approved",
    State.FAILED: "Not posted",
    State.PUBLISHED: "Posted",
    State.VERIFIED: "Posted and checked",
    State.CANCELLED: "Cancelled",
}
STILL_WIDTH = 320  # pixels: enough for a card in the chat, small enough to travel with the answer


def group(state: State) -> Group:
    if state in NEEDS:
        return "needs"
    if state in GOING:
        return "going"
    if state in POSTED:
        return "posted"
    return "stopped"


def said(ctx: Context, target: TargetRecord) -> str:
    if target.state in POSTED and is_draft(target):
        return "In your TikTok app, ready for you to post"
    if target.state is State.VERIFIED and state_label(ctx, target) != State.VERIFIED.value:
        return "Posted"  # live, but the network shows nothing back to check
    return SAID.get(target.state, target.state.value)


def video_name(file: Path) -> str:
    """The video by its file name only: a whole path would tell an agent coming in over HTTP how this
    computer's folders and user are named, and the person knows their video by its name."""
    return shown(file.name)


def post_card(
    settings: Settings, ctx: Context, target_id: int, known: Mapping[int, Screen] | None = None
) -> dict[str, Any]:
    """The video of `target_id` with the post each of its networks gets, as it will look there. A post still
    waiting for approval shows what would go out and anything that stops it; one already on its way or posted
    shows where it stands and its link. Cancelled ones are left out. `known`: review screens the caller already
    worked out, by target, so the network is not asked for the account's name twice."""
    asked = ctx.targets.get(target_id)
    post = ctx.posts.get(asked.post_id)
    cards = [
        _network_card(settings, ctx, target, (known or {}).get(target.id))
        for target in ctx.targets.for_post(post.id)
        if target.state is not State.CANCELLED
    ]
    return {"view": "post", "video": video_name(post.source_path), "posts": cards}


def _network_card(settings: Settings, ctx: Context, target: TargetRecord, screen: Screen | None) -> dict[str, Any]:
    if target.state is State.DRAFTED:
        return _waiting_card(settings, ctx, target, screen)
    draft = ctx.targets.draft(target.id)
    sends = _sends(ctx, target.platform)
    return _card(
        settings,
        ctx,
        target,
        title=shown(draft.title) if draft and "title" in sends else "",
        text=shown(draft.text, allow="\n\t") if draft else "",
        tags=[shown(tag) for tag in draft.tags] if draft and "tags" in sends else [],
        problems=[shown(target.last_error)] if target.last_error and group(target.state) == "needs" else [],
    )


def _waiting_card(settings: Settings, ctx: Context, target: TargetRecord, screen: Screen | None) -> dict[str, Any]:
    """A post waiting for approval: exactly what the approval will show, from the same screen. When the screen
    cannot be worked out, the card says so, and offers nothing to approve."""
    try:
        screen = screen or review_screen(ctx, target, settings.timezone)
    except KNOWN as err:
        return _card(settings, ctx, target, problems=[shown(str(err))])
    except Exception as err:  # a network's own client failing on one card must not hide the others
        return _card(
            settings, ctx, target, problems=[f"It could not be checked ({type(err).__name__}): ask in the chat"]
        )
    return _card(
        settings,
        ctx,
        target,
        account=screen.account,
        who=screen.who,
        public=screen.public,
        when=screen.when,
        title=screen.title,
        text=screen.text,
        tags=list(screen.tags),
        problems=[f"{p.field}: {p.message}" for p in screen.problems],
    )


def _card(settings: Settings, ctx: Context, target: TargetRecord, **shown_as: Any) -> dict[str, Any]:
    """One network's part of the card: where it stands, and its post as `shown_as` says, or from the record."""
    drafted_in_app = is_draft(target)
    return {
        "target": target.id,
        "platform": target.platform,
        "network": NETWORKS.get(target.platform, target.platform),
        "group": group(target.state),
        "state": said(ctx, target),
        "drafted": target.state is State.DRAFTED,
        "link": target.remote_url or "",
        "account": shown(target.account_id),
        "who": IN_APP_WHO if drafted_in_app else WHO[target.visibility],
        "public": target.visibility is Visibility.PUBLIC and not drafted_in_app,
        "when": _when(settings, target),
        "muted": target.sound is Sound.MUTE,
        "title": "",
        "text": "",
        "tags": [],
        "problems": [],
    } | shown_as


def _sends(ctx: Context, platform: str) -> frozenset[str]:
    """The fields the network shows: a title on a network that has none would preview something it never posts."""
    try:
        return frozenset(ctx.platform(platform).capabilities.sends)
    except KNOWN:
        return frozenset({"text"})


def _when(settings: Settings, target: TargetRecord) -> str:
    return spoken_time(target.publish_at, settings.timezone) if target.publish_at else "Right away"


def still(file: Path, duration_s: float) -> str | None:
    """One frame from the middle of the video as a small JPEG data URL, for the card to show the post's look. None
    when the frame cannot be read: the card then shows a plain frame instead."""
    with tempfile.TemporaryDirectory(prefix="videochain-still-") as folder:
        try:
            (picture,) = frames(file, duration_s, 1, Path(folder), width=STILL_WIDTH)
        except Exception:  # a picture is a nicety: nothing about it may stop the preview
            return None
        return "data:image/jpeg;base64," + base64.b64encode(picture.read_bytes()).decode("ascii")


def _headline(ctx: Context, platform: str, title: str, text: str) -> str:
    """The line a person knows a post by: its title where the network shows one, or the text's first line."""
    line = title if title and "title" in _sends(ctx, platform) else text.split("\n")[0]
    return shown(line[:80])


def dashboard(settings: Settings, ctx: Context) -> dict[str, Any]:
    """Every video and where each of its posts stands, newest first, with how many need the person."""
    videos = []
    counts = {"needs": 0, "going": 0, "posted": 0}
    for post in reversed(ctx.posts.all()):
        rows = []
        for target in ctx.targets.for_post(post.id):
            kind = group(target.state)
            if kind == "stopped":
                continue
            counts[kind] += 1
            draft = ctx.targets.draft(target.id)
            rows.append(
                {
                    "target": target.id,
                    "platform": target.platform,
                    "network": NETWORKS.get(target.platform, target.platform),
                    "group": kind,
                    "state": said(ctx, target),
                    "when": _when(settings, target) if target.publish_at else "",
                    "title": _headline(ctx, target.platform, draft.title, draft.text) if draft else "",
                    "link": target.remote_url or "",
                }
            )
        if rows:
            videos.append({"post": post.id, "video": video_name(post.source_path), "targets": rows})
    return {"view": "dashboard", "counts": counts, "videos": videos}
