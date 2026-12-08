"""Approve one target: bind the person's yes to the exact request it covers."""

from __future__ import annotations

from ..domain.digest import approval_digest
from .context import Context, HasProblems


def approve(ctx: Context, target_id: int) -> str:
    """Record the approval and return its digest. The CLI asks for the typed code before calling this."""
    target = ctx.targets.get(target_id)
    request = ctx.request_for(target)
    if problems := ctx.problems(request, ctx.clock.now()):
        raise HasProblems(problems)
    digest = approval_digest(request)
    ctx.targets.approve(target_id, digest, ctx.clock.now())
    return digest
