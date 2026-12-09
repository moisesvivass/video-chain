"""Read a published post back and compare it with what was approved."""

from __future__ import annotations

from datetime import timedelta

from ..domain.compare import compared, differences
from ..domain.states import Event, State
from ..store.records import TargetRecord
from ..store.targets import Outcome
from .context import Context, Refused

VERIFY_WINDOW = timedelta(minutes=30)
"""Platforms show changes with a delay: a difference counts as a mismatch only after this long."""


def verify(ctx: Context, target_id: int) -> TargetRecord:
    target = ctx.targets.get(target_id)
    if target.state is not State.PUBLISHED or target.remote_id is None:
        raise Refused(f"target {target_id} is {target.state.value}: only published posts are verified")
    platform = ctx.platform(target.platform)
    now = ctx.clock.now()
    request = ctx.adapter_request(target)
    post = platform.readback(target.remote_id)
    fields = platform.capabilities.readback_fields
    found = differences(request, post, fields, now)
    if not found:
        # what the check covered: a private TikTok post, for one, can't be read back at all
        return ctx.targets.apply(
            target_id, Event.VERIFIED, now, detail={"checked": compared(request, post, fields, now)}
        )
    published_at = max(e.at for e in ctx.events.for_target(target_id) if e.kind in (Event.PUBLISHED, Event.FOUND))
    if now - published_at < VERIFY_WINDOW:
        return target  # try again on a later run
    return ctx.targets.apply(target_id, Event.MISMATCH, now, outcome=Outcome(error="; ".join(found)))


def accept(ctx: Context, target_id: int) -> TargetRecord:
    """A person accepts a mismatch as it is on the platform."""
    return ctx.targets.apply(target_id, Event.ACCEPT, ctx.clock.now(), detail={"by": "person"})
