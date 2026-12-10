from datetime import timedelta

import pytest

from tests.factories import NOW
from videochain.domain.gate import APPROVAL_LIFETIME, Allow, Expired, Refuse, Wait, decide
from videochain.domain.states import State


def run(**changes: object) -> object:
    args: dict[str, object] = {
        "state": State.APPROVED,
        "approved_digest": "d1",
        "approved_at": NOW - timedelta(hours=1),
        "current_digest": "d1",
        "intent_open": False,
        "due_at": None,
        "publish_at": None,
        "now": NOW,
    }
    args.update(changes)
    return decide(**args)  # type: ignore[arg-type]


def test_allows_an_approved_current_target() -> None:
    assert run() == Allow()


def test_allows_a_queued_target_that_is_due() -> None:
    assert run(state=State.QUEUED, due_at=NOW) == Allow()


def test_waits_for_a_target_that_is_not_due() -> None:
    later = NOW + timedelta(hours=2)
    assert run(state=State.QUEUED, due_at=later) == Wait(later)


def test_refuses_without_approval() -> None:
    assert isinstance(run(approved_digest=None), Refuse)


def test_refuses_a_stale_approval() -> None:
    decision = run(current_digest="d2")
    assert isinstance(decision, Refuse)
    assert "approve it again" in decision.reason


def test_refuses_when_an_upload_already_started() -> None:
    decision = run(intent_open=True)
    assert isinstance(decision, Refuse)
    assert "never started twice" in decision.reason


def test_refuses_every_state_but_approved_and_queued() -> None:
    for state in State:
        if state not in (State.APPROVED, State.QUEUED):
            assert isinstance(run(state=state), Refuse), state


def test_an_old_approval_is_not_acted_on() -> None:
    decision = run(approved_at=NOW - APPROVAL_LIFETIME)
    assert isinstance(decision, Expired) and "approve it again" in decision.reason


def test_a_post_scheduled_far_ahead_keeps_its_approval_until_its_time() -> None:
    at = NOW + timedelta(days=20)
    assert run(state=State.QUEUED, approved_at=NOW - timedelta(days=10), publish_at=at, due_at=at) == Wait(at)
    late = run(state=State.QUEUED, approved_at=NOW - timedelta(days=30), publish_at=NOW - timedelta(days=2))
    assert isinstance(late, Expired)  # the computer was off for days: ask before posting it late


@pytest.mark.parametrize(
    ("state", "says"),
    [
        (State.DRAFTED, "not approved yet"),
        (State.VERIFIED, "already published"),
        (State.FAILED, "retry it"),
        (State.CANCELLED, "never be published"),
    ],
)
def test_each_refusal_says_what_would_change_it(state: State, says: str) -> None:
    decision = run(state=state)
    assert isinstance(decision, Refuse) and says in decision.reason
