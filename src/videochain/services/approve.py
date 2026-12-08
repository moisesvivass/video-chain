"""Approve one target: bind the person's yes to the exact request it covers."""

from __future__ import annotations

from ..domain.digest import approval_digest
from .context import Context, HasProblems, Refused


def approve(ctx: Context, target_id: int, shown_digest: str | None = None) -> str:
    """Record the approval and return its digest. The CLI shows the request, asks for the typed code, and
    passes the digest of what it showed: if the target changed meanwhile, nothing is approved."""
    target = ctx.targets.get(target_id)
    request = ctx.request_for(target)
    if problems := ctx.problems(request, ctx.clock.now()):
        raise HasProblems(problems)
    digest = approval_digest(request)
    if shown_digest is not None and shown_digest != digest:
        raise Refused("the target changed while you were reviewing it: review it again")
    ctx.targets.approve(target_id, digest, ctx.clock.now())
    return digest
