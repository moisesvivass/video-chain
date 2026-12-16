import pytest
from hypothesis import given
from hypothesis import strategies as st

from videochain.domain.states import (
    HOLDS_INTENT,
    OPENS_INTENT,
    RELEASES_INTENT,
    TRANSITIONS,
    Event,
    IllegalTransition,
    State,
    transition,
)


def test_every_state_has_a_row() -> None:
    assert set(TRANSITIONS) == set(State)


def test_illegal_transition_names_state_and_event() -> None:
    with pytest.raises(IllegalTransition, match="cannot start a target that is drafted"):
        transition(State.DRAFTED, Event.START)


def test_a_finished_target_accepts_nothing_and_a_cancelled_one_only_starts_over() -> None:
    assert TRANSITIONS[State.VERIFIED] == {}
    assert TRANSITIONS[State.CANCELLED] == {Event.REOPEN: State.NEW}


def test_start_only_from_approved_or_queued() -> None:
    sources = {s for s, row in TRANSITIONS.items() if Event.START in row}
    assert sources == {State.APPROVED, State.QUEUED}


def test_any_edit_before_upload_voids_the_approval() -> None:
    for state in (State.APPROVED, State.QUEUED):
        assert transition(state, Event.EDIT) is State.DRAFTED


def test_uncertain_never_leads_back_to_publishing_without_a_person() -> None:
    assert set(TRANSITIONS[State.UNCERTAIN].values()) == {State.PUBLISHED, State.DRAFTED}


@given(st.lists(st.sampled_from(list(Event)), max_size=60))
def test_no_event_sequence_starts_a_second_upload(events: list[Event]) -> None:
    """Walk random legal paths. An upload may start again only after an event that proves nothing was posted
    (or a person says so), and never after the post was published."""
    state, intent_open, ever_published = State.NEW, False, False
    for event in events:
        if event not in TRANSITIONS[state]:
            continue
        if event in OPENS_INTENT:
            assert not intent_open, "a second upload started while one was open"
            assert not ever_published, "an upload started after the post was published"
            intent_open = True
        if event in RELEASES_INTENT:
            intent_open = False
        state = transition(state, event)
        ever_published = ever_published or state is State.PUBLISHED
        if state in HOLDS_INTENT:
            assert intent_open, f"{state} without an open intent"


def test_approving_a_post_with_no_text_says_what_to_do() -> None:
    with pytest.raises(IllegalTransition, match=r"^this post has no text yet.*write its text first$"):
        transition(State.NEW, Event.APPROVE)
