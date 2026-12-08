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
    (State.PAUSED, resume),
    (State.PROCESSING, resume),
    (State.QUEUED, publish),
    (State.UNCERTAIN, reconcile),
    (State.PUBLISHED, verify),
)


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
        return Line(target.id, target.state, None, str(err))
    except Exception as exc:  # only the type: the message may hold request data
        return Line(target.id, target.state, ctx.targets.get(target.id).state, f"unexpected {type(exc).__name__}")
    return Line(target.id, target.state, after.state, after.last_error or "")
