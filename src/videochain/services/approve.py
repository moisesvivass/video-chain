"""Approve one target: bind the person's yes to the exact request it covers."""

from __future__ import annotations

from ..domain.digest import approval_digest
from ..domain.states import Event, State, transition
from ..store.records import TargetRecord
from .context import Context, HasProblems, Refused


def already_approved(target: TargetRecord) -> bool:
    """True if the target is approved already; IllegalTransition if it cannot be approved. Checked before
    anything is shown, so nobody types a code for a target that was never going to take it."""
    if target.state is State.APPROVED:
        return True
    transition(target.state, Event.APPROVE)
    return False


def approve(ctx: Context, target_id: int, shown_digest: str | None = None, via: str = "") -> str:
    """Record the approval and return its digest. The CLI shows the request, asks for the typed code, and
    passes the digest of what it showed: if the target changed meanwhile, nothing is approved. `via` records
    where the yes was given."""
    target = ctx.targets.get(target_id)
    if already_approved(target):
        raise Refused(f"target {target_id} is already approved")
    request = ctx.request_for(target)
    if problems := ctx.problems(request, ctx.clock.now()):
        raise HasProblems(problems)
    digest = approval_digest(request)
    if shown_digest is not None and shown_digest != digest:
        raise Refused("the post changed while you were looking at it: ask to see it again")
    ctx.targets.approve(target_id, digest, ctx.clock.now(), via)
    return digest
