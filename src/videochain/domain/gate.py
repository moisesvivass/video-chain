"""The gate's decision, pure. `services.publish` acts on it; nothing else may start an upload."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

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


@dataclass(frozen=True)
class Expired:
    """The approval is too old to act on: the person approves again."""

    reason: str


type Decision = Allow | Wait | Refuse | Expired

APPROVAL_LIFETIME = timedelta(days=7)
"""How long a yes stays good, so an approval forgotten for weeks never publishes."""
LATE_GRACE = timedelta(days=1)
"""How long after its scheduled time a post may still go out on that approval (the computer was off)."""


def approval_expires(approved_at: datetime, publish_at: datetime | None) -> datetime:
    """A week after the approval, or a day after the scheduled time if that is later."""
    end = approved_at + APPROVAL_LIFETIME
    return max(end, publish_at + LATE_GRACE) if publish_at is not None else end


ALREADY_OUT = frozenset({State.PUBLISHED, State.VERIFIED, State.MISMATCH})


def _why_not(state: State) -> str:
    """Why a target in this state cannot start an upload, and what would change that."""
    if state in ALREADY_OUT:
        return "it is already published, and a target is never uploaded twice"
    if state is State.CANCELLED:
        return "it was cancelled, so it will never be published"
    if state is State.FAILED:
        return "it failed: fix the cause, retry it, and approve it again"
    if state in (State.NEW, State.DRAFTED):
        return f"it is {state.value} and not approved yet: the person approves it first"
    return f"it is {state.value}: an upload is already under way"


def decide(
    *,
    state: State,
    approved_digest: str | None,
    approved_at: datetime | None,
    current_digest: str,
    intent_open: bool,
    due_at: datetime | None,
    publish_at: datetime | None,
    now: datetime,
) -> Decision:
    """May an upload start for this target, now?

    `due_at` is when the chain itself must start the upload: the scheduled time on a platform that cannot
    schedule, None otherwise (publish now, or let the platform hold it)."""
    if state not in (State.APPROVED, State.QUEUED):
        return Refuse(_why_not(state))
    if approved_digest is None:
        return Refuse("nobody approved this target")
    if approved_digest != current_digest:
        return Refuse("what would be published is not what was approved: approve it again")
    if intent_open:
        return Refuse("an upload already started for this target: it is never started twice")
    if approved_at is not None and now >= approval_expires(approved_at, publish_at):
        return Expired(
            f"it was approved on {approved_at:%Y-%m-%d}, too long ago to act on: look at it and approve it again"
        )
    if due_at is not None and due_at > now:
        return Wait(due_at)
    return Allow()
