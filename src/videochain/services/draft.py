"""Write the first draft of each target of a post, from the chosen writer. One that already has a text keeps it:
adding a network to a video must not undo what somebody wrote for the others."""

from __future__ import annotations

from datetime import datetime, time
from pathlib import Path

from ..domain.models import Draft
from ..domain.states import EDITABLE, State
from ..media.frames import frames
from ..recipe.brief import Brief, RecipeError, Writer
from .context import Context, NotReady, post_folder, refuse_oversized

DAILY_CAP = 10
"""Calls an AI writer may make per day (UTC). Each call drafts every platform of one video, so this is ten
videos a day. A call is counted before it is made, so a refused or failed answer counts too: it was paid."""

PAID_CALL = "paid_call"  # the event that records one call to a paid writer


def draft(ctx: Context, post_id: int, writer: Writer, work_dir: Path, daily_cap: int = DAILY_CAP) -> dict[int, Draft]:
    post = ctx.posts.get(post_id)
    everyone = ctx.targets.for_post(post_id)
    targets = [t for t in everyone if t.state is State.NEW]
    if not targets:
        if any(t.state in EDITABLE for t in everyone):
            return {}
        raise NotReady(f"post {post_id} has no target that can take a draft")
    now = ctx.clock.now()
    if writer.metered:
        midnight = datetime.combine(now.date(), time(), tzinfo=now.tzinfo)
        used = ctx.events.count(PAID_CALL, midnight)
        if used >= daily_cap:
            raise RecipeError(f"the daily cap of {daily_cap} AI calls is reached: write these drafts by hand")

    stills = frames(post.source_path, post.media.duration_s, writer.frames, post_folder(work_dir, post_id))
    brief = Brief(
        notes=post.notes,
        media=post.media,
        frames=tuple(stills),
        platforms={t.platform: ctx.platform(t.platform).capabilities.limits for t in targets},
    )
    if writer.metered:
        # recorded before the call: a call that fails was still paid for
        ctx.events.record(PAID_CALL, now, {"author": writer.author, "post": post_id})
    proposed = writer.write(brief)
    written = {}
    for t in targets:
        d = proposed[t.platform]
        refuse_oversized(d.title, d.text, d.tags)
        written[t.id] = ctx.targets.write_draft(
            t.id, text=d.text, title=d.title, tags=d.tags, author=writer.author, now=now
        )
    return written
