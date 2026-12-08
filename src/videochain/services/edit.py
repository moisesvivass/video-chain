"""Change a target's draft or settings. Any change voids the approval."""

from __future__ import annotations

from datetime import datetime

from ..domain.models import Draft, Visibility
from ..store.records import TargetRecord
from .context import Context


def edit(
    ctx: Context,
    target_id: int,
    *,
    title: str | None = None,
    text: str | None = None,
    tags: tuple[str, ...] | None = None,
    visibility: Visibility | None = None,
    publish_at: datetime | None = None,
    clear_time: bool = False,
) -> TargetRecord:
    """Fields left as None keep their value. `clear_time` makes the target publish when approved."""
    now = ctx.clock.now()
    if title is not None or text is not None or tags is not None:
        current = ctx.targets.draft(target_id) or Draft(version=0, text="")
        ctx.targets.write_draft(
            target_id,
            title=current.title if title is None else title,
            text=current.text if text is None else text,
            tags=current.tags if tags is None else tags,
            author="person",
            now=now,
        )
    if visibility is not None:
        ctx.targets.change_settings(target_id, now, visibility=visibility)
    if publish_at is not None or clear_time:
        ctx.targets.change_settings(target_id, now, publish_at=publish_at)
    return ctx.targets.get(target_id)
