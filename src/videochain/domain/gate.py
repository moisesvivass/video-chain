"""The gate's decision, pure. `services.publish` acts on it; nothing else may start an upload."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .states import State


@dataclass(frozen=True)
class Allow:
    pass


@dataclass(frozen=True)
class Wait:
    """Approved and current, but not due yet."""

    until: datetime


@dataclass(frozen=True)
class Refuse:
    reason: str


type Decision = Allow | Wait | Refuse


def decide(
    *,
    state: State,
    approved_digest: str | None,
    current_digest: str,
    intent_open: bool,
    due_at: datetime | None,
    now: datetime,
) -> Decision:
    """May an upload start for this target, now?

    `due_at` is when the chain itself must start the upload: the scheduled time on a platform that cannot
    schedule, None otherwise (publish now, or let the platform hold it)."""
    if state not in (State.APPROVED, State.QUEUED):
        return Refuse(f"the target is {state.value}, not approved")
    if approved_digest is None:
        return Refuse("nobody approved this target")
    if approved_digest != current_digest:
        return Refuse("what would be published is not what was approved: approve it again")
    if intent_open:
        return Refuse("an upload already started for this target: it is never started twice")
    if due_at is not None and due_at > now:
        return Wait(due_at)
    return Allow()
