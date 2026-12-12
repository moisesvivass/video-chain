"""One unattended run: everything that is due, in a safe order, under the runner lock.

Run it by hand or from the OS scheduler. One target failing never stops the others."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..domain.errors import PlatformError
from ..domain.states import State
from ..store.lock import runner_lock
from ..store.records import TargetRecord
from .context import Context, HasProblems, NotReady, Refused
from .publish import publish, reconcile, resume
from .verify import verify

STEPS: tuple[tuple[State, Callable[[Context, int], TargetRecord]], ...] = (
    (State.PUBLISHING, resume),  # only after a crash: this run holds the lock, so no upload is live
    (State.APPROVED, publish),  # starts now, or queues for its time
    (State.PAUSED, resume),
    (State.PROCESSING, resume),
    (State.QUEUED, publish),
    (State.UNCERTAIN, reconcile),
    (State.PUBLISHED, verify),
)


_STEP_FOR = dict(STEPS)


def advance(ctx: Context, target_id: int) -> TargetRecord:
    """Take one target one step further, the same step `tick` would for its state: start an approved
    upload, continue one that is uploading, paused or processing, ask the platform about an uncertain one,
    or verify a published post. Any other state gets publish's own refusal. The caller holds the lock."""
    return _STEP_FOR.get(ctx.targets.get(target_id).state, publish)(ctx, target_id)


def publish_step(ctx: Context, target_id: int) -> tuple[TargetRecord, str]:
    """What `videochain publish` does: advance the target and, once it is published, read it back at once.
    A failed read-back never undoes a live post: the target stays published, `tick` verifies it later, and
    the note says why."""
    after = advance(ctx, target_id)
    if after.state is not State.PUBLISHED:
        return after, ""
    try:
        return advance(ctx, target_id), ""
    except PlatformError as err:
        return after, f"read-back failed ({err.reason}); `videochain tick` will check it again"


@dataclass(frozen=True)
class Line:
    target_id: int
    before: State
    after: State | None
    note: str = ""


def tick(ctx: Context, lock_path: Path) -> list[Line]:
    report: list[Line] = []
    with runner_lock(lock_path):
        for state, step in STEPS:
            for target in ctx.targets.in_states(state):
                report.append(_step(ctx, target, step))
    return report


def _step(ctx: Context, target: TargetRecord, step: Callable[[Context, int], TargetRecord]) -> Line:
    try:
        after = step(ctx, target.id)
    except (Refused, HasProblems, NotReady, PlatformError) as err:
        now = ctx.targets.get(target.id).state  # a refusal may still move it: an expired approval goes back
        return Line(target.id, target.state, None if now is target.state else now, str(err))
    except Exception as exc:  # only the type: the message may hold request data
        return Line(target.id, target.state, ctx.targets.get(target.id).state, f"unexpected {type(exc).__name__}")
    note = " ".join(filter(None, (after.last_error, after.last_advice and f"For the person: {after.last_advice}")))
    return Line(target.id, target.state, after.state, note)
