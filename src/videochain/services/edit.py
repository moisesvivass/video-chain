"""Change a target's draft or settings. Any change voids the approval."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from ..domain.models import Draft, Visibility
from ..domain.states import Event, State
from ..store.records import TargetRecord
from ..store.targets import Outcome
from .context import Context, Refused, refuse_oversized, refuse_unknown_options, visibility_on

# The states the state machine lets cancel. A paused target may have sent something: `cancel` looks.
CANCELLABLE = frozenset({State.NEW, State.DRAFTED, State.APPROVED, State.QUEUED, State.PAUSED})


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
    set_options: Mapping[str, str] | None = None,
    remove_options: tuple[str, ...] = (),
    author: str = "person",
) -> TargetRecord:
    """Fields left as None keep their value. `clear_time` makes the target publish when approved.

    `set_options` adds or changes options, `remove_options` takes them away; the others stay as they are."""
    now = ctx.clock.now()
    changes: dict[str, Any] = {}
    if visibility is not None:  # refused before anything is written, like the options below
        changes["visibility"] = visibility_on(ctx, ctx.targets.get(target_id).platform, visibility)
    if publish_at is not None or clear_time:
        changes["publish_at"] = publish_at
    if set_options or remove_options:  # checked before anything is written, so a refused edit changes nothing
        target = ctx.targets.get(target_id)
        options = {**target.options, **(set_options or {})}
        for key in remove_options:
            options.pop(key, None)
        refuse_unknown_options(ctx, target.platform, options)
        if options != target.options:  # an edit that changes nothing leaves the approval in place
            changes["options"] = options
    if title is not None or text is not None or tags is not None:
        refuse_oversized(title, text, tags)
        current = ctx.targets.draft(target_id) or Draft(version=0, text="")
        ctx.targets.write_draft(
            target_id,
            title=current.title if title is None else title,
            text=current.text if text is None else text,
            tags=current.tags if tags is None else tags,
            author=author,
            now=now,
        )
    if changes:  # one transaction and one event, however many settings change
        return ctx.targets.change_settings(target_id, now, **changes)
    return ctx.targets.get(target_id)


def cancel(ctx: Context, target_id: int, by: str = "person") -> TargetRecord:
    """Stop a target before it goes out: it is never published, unless the video is added again. Something
    already sent cannot be cancelled here; delete it on the network. A paused upload that had sent something
    stops too, but as `uncertain`: a person says whether it is there."""
    target = ctx.targets.get(target_id)
    if target.state not in CANCELLABLE:
        raise Refused(
            f"target {target_id} is {target.state.value}: only a target not yet sent can be cancelled; "
            "anything already on the network is deleted there"
        )
    intent = ctx.targets.open_intent(target_id)
    if intent is not None and intent.checkpoint:
        outcome = Outcome(error="cancelled during its upload")
        return ctx.targets.apply(target_id, Event.UNCERTAIN, ctx.clock.now(), outcome=outcome, detail={"by": by})
    return ctx.targets.apply(target_id, Event.CANCEL, ctx.clock.now(), detail={"by": by})


def retry(ctx: Context, target_id: int) -> TargetRecord:
    """Send a failed target back to drafted, as it is, once its cause is fixed outside the chain (say, the
    account was public). It needs approving again, like any edit."""
    target = ctx.targets.get(target_id)
    if target.state is not State.FAILED:
        raise Refused(f"target {target_id} is {target.state.value}: only a failed target is retried")
    return ctx.targets.apply(target_id, Event.EDIT, ctx.clock.now(), detail={"retry": True})
