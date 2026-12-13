"""The target state machine. Every state change in the chain goes through `transition`."""

from __future__ import annotations

from enum import StrEnum


class State(StrEnum):
    NEW = "new"
    DRAFTED = "drafted"
    APPROVED = "approved"
    QUEUED = "queued"
    PUBLISHING = "publishing"
    PROCESSING = "processing"
    PAUSED = "paused"
    UNCERTAIN = "uncertain"
    PUBLISHED = "published"
    VERIFIED = "verified"
    MISMATCH = "mismatch"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Event(StrEnum):
    DRAFT = "draft"  # a first draft was written
    EDIT = "edit"  # the draft or its settings changed: any approval is void
    APPROVE = "approve"  # a person approved this exact digest
    QUEUE = "queue"  # approved; waits for its time (the platform cannot schedule)
    START = "start"  # the gate passed and an intent was opened
    PROCESSING = "processing"  # the platform accepted the upload and is still processing it
    PUBLISHED = "published"  # the platform confirmed the post
    PAUSE = "pause"  # a limit or auth error; the intent stays open
    RESUME = "resume"  # after a pause, from the saved checkpoint
    UNCERTAIN = "uncertain"  # something may have been posted
    FOUND = "found"  # reconcile, or a person, found the post
    NOT_POSTED = "not_posted"  # a person declares nothing was posted; the intent is released
    FAIL = "fail"  # proven that nothing was posted, or the platform rejected it
    VERIFIED = "verified"  # the read-back matches what was approved
    MISMATCH = "mismatch"  # the read-back differs
    ACCEPT = "accept"  # a person accepts a mismatch
    CANCEL = "cancel"  # before anything was sent
    REOPEN = "reopen"  # a cancelled target is wanted again


_S, _E = State, Event

TRANSITIONS: dict[State, dict[Event, State]] = {
    _S.NEW: {_E.DRAFT: _S.DRAFTED, _E.CANCEL: _S.CANCELLED},
    _S.DRAFTED: {_E.EDIT: _S.DRAFTED, _E.APPROVE: _S.APPROVED, _E.CANCEL: _S.CANCELLED},
    _S.APPROVED: {_E.EDIT: _S.DRAFTED, _E.QUEUE: _S.QUEUED, _E.START: _S.PUBLISHING, _E.CANCEL: _S.CANCELLED},
    _S.QUEUED: {_E.EDIT: _S.DRAFTED, _E.START: _S.PUBLISHING, _E.CANCEL: _S.CANCELLED},
    _S.PUBLISHING: {
        _E.PROCESSING: _S.PROCESSING,
        _E.PUBLISHED: _S.PUBLISHED,
        _E.PAUSE: _S.PAUSED,
        _E.UNCERTAIN: _S.UNCERTAIN,
        _E.FAIL: _S.FAILED,
    },
    _S.PROCESSING: {
        _E.PROCESSING: _S.PROCESSING,
        _E.PUBLISHED: _S.PUBLISHED,
        _E.PAUSE: _S.PAUSED,
        _E.UNCERTAIN: _S.UNCERTAIN,
        _E.FAIL: _S.FAILED,
    },
    _S.PAUSED: {
        _E.RESUME: _S.PUBLISHING,
        _E.UNCERTAIN: _S.UNCERTAIN,  # stopped for good with something already sent
        _E.NOT_POSTED: _S.DRAFTED,  # its approval ran out before anything was sent
        _E.CANCEL: _S.CANCELLED,
    },
    _S.UNCERTAIN: {_E.FOUND: _S.PUBLISHED, _E.NOT_POSTED: _S.DRAFTED},
    _S.PUBLISHED: {_E.VERIFIED: _S.VERIFIED, _E.MISMATCH: _S.MISMATCH},
    _S.MISMATCH: {_E.ACCEPT: _S.VERIFIED, _E.VERIFIED: _S.VERIFIED},
    _S.FAILED: {_E.EDIT: _S.DRAFTED},
    _S.VERIFIED: {},
    _S.CANCELLED: {_E.REOPEN: _S.NEW},
}

OPENS_INTENT = frozenset({Event.START})
"""The only event that opens an upload intent."""

RELEASES_INTENT = frozenset({Event.FAIL, Event.NOT_POSTED, Event.CANCEL})
"""The only events that release one: proof that nothing was posted, or a person's word. The services cancel
a paused target only when the platform was never given anything."""

VOIDS_APPROVAL = frozenset({Event.EDIT, Event.NOT_POSTED, Event.CANCEL})
"""After these the target needs a new approval before anything can start."""

HOLDS_INTENT = frozenset({State.PUBLISHING, State.PROCESSING, State.PAUSED, State.UNCERTAIN})
"""States in which an intent is open."""

EDITABLE = frozenset({State.DRAFTED, State.APPROVED, State.QUEUED, State.FAILED})
"""States in which the draft may change."""


PLAINER = {
    (State.NEW, Event.APPROVE): "this post has no text yet, so there is nothing to approve: write its text first",
}
"""What a person can do about the refusals they meet most, in their words."""


class IllegalTransition(ValueError):
    def __init__(self, state: State, event: Event) -> None:
        super().__init__(PLAINER.get((state, event), f"cannot {event.value} a target that is {state.value}"))
        self.state, self.event = state, event


def transition(state: State, event: Event) -> State:
    """The next state, or IllegalTransition."""
    try:
        return TRANSITIONS[state][event]
    except KeyError:
        raise IllegalTransition(state, event) from None
