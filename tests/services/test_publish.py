from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from tests.fake_platform import STEPS, Crash, FakePlatform
from tests.fakes import FixedClock
from tests.services.conftest import approved_target
from videochain.config.settings import Settings
from videochain.domain.digest import approval_digest
from videochain.domain.errors import ErrorKind, PlatformError
from videochain.domain.gate import APPROVAL_LIFETIME
from videochain.domain.states import Event, State
from videochain.frontend.calls import where_and_why
from videochain.mcp.server import post_progress
from videochain.services.approve import approve
from videochain.services.context import Context, Refused
from videochain.services.publish import publish, reconcile, resolve, resume
from videochain.services.tick import tick
from videochain.store.targets import Outcome


def state(ctx: Context, target_id: int) -> State:
    return ctx.targets.get(target_id).state


def test_publishes_an_approved_target(ctx: Context, fake: FakePlatform, video: Path) -> None:
    target_id = approved_target(ctx, video)
    after = publish(ctx, target_id)
    assert after.state is State.PUBLISHED and after.remote_id == f"{target_id}-s1"
    assert fake.sessions == 1


def test_never_publishes_twice(ctx: Context, fake: FakePlatform, video: Path) -> None:
    target_id = approved_target(ctx, video)
    publish(ctx, target_id)
    with pytest.raises(Refused, match="already published, and a target is never uploaded twice"):
        publish(ctx, target_id)
    assert fake.sessions == 1


def test_an_edit_after_approval_blocks_publishing(ctx: Context, fake: FakePlatform, video: Path) -> None:
    target_id = approved_target(ctx, video)
    ctx.targets.write_draft(target_id, text="changed", title="A title", tags=(), author="person", now=ctx.clock.now())
    with pytest.raises(Refused):
        publish(ctx, target_id)
    assert fake.sessions == 0


def test_a_file_changed_on_disk_after_approval_is_refused(ctx: Context, fake: FakePlatform, video: Path) -> None:
    target_id = approved_target(ctx, video)
    video.write_bytes(b"something else")
    with pytest.raises(Refused, match="add the video again from where it is now"):
        publish(ctx, target_id)
    assert fake.sessions == 0 and state(ctx, target_id) is State.APPROVED
    assert ctx.targets.open_intent(target_id) is None


def test_a_platform_that_cannot_schedule_is_queued_then_published_when_due(
    ctx: Context, fake: FakePlatform, clock: FixedClock, video: Path, tmp_path: Path
) -> None:
    target_id = approved_target(ctx, video, publish_at=clock.now() + timedelta(hours=2))
    assert publish(ctx, target_id).state is State.QUEUED
    tick(ctx, tmp_path / "run.lock")
    assert state(ctx, target_id) is State.QUEUED and fake.sessions == 0
    clock.advance(timedelta(hours=2))
    tick(ctx, tmp_path / "run.lock")
    assert state(ctx, target_id) in (State.PUBLISHED, State.VERIFIED)
    assert fake.sent[0].publish_at is None  # the chain did the scheduling, so no time is sent


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        (ErrorKind.TRANSIENT, State.PAUSED),
        (ErrorKind.LIMIT, State.PAUSED),
        (ErrorKind.AUTH, State.PAUSED),
        (ErrorKind.INVALID, State.FAILED),
        (ErrorKind.UNCERTAIN, State.UNCERTAIN),
    ],
)
def test_each_error_kind_has_one_handling(
    ctx: Context, fake: FakePlatform, video: Path, kind: ErrorKind, expected: State
) -> None:
    target_id = approved_target(ctx, video)
    fake.faults["mid_upload"] = PlatformError(kind, "nope")
    after = publish(ctx, target_id)
    assert after.state is expected and after.last_error == "nope"
    assert (ctx.targets.open_intent(target_id) is None) == (expected is State.FAILED)


def test_a_limit_pauses_until_the_platform_says(
    ctx: Context, fake: FakePlatform, clock: FixedClock, video: Path
) -> None:
    target_id = approved_target(ctx, video)
    fake.faults["before_session"] = PlatformError(ErrorKind.LIMIT, "quota", clock.now() + timedelta(hours=3))
    assert publish(ctx, target_id).paused_until == clock.now() + timedelta(hours=3)
    assert resume(ctx, target_id).state is State.PAUSED  # too early: nothing is sent
    clock.advance(timedelta(hours=3))
    assert resume(ctx, target_id).state is State.PUBLISHED
    assert fake.sessions == 1


def test_a_paused_upload_resumes_its_session(ctx: Context, fake: FakePlatform, clock: FixedClock, video: Path) -> None:
    target_id = approved_target(ctx, video)
    fake.faults["mid_upload"] = PlatformError(ErrorKind.TRANSIENT, "reset")
    publish(ctx, target_id)
    clock.advance(timedelta(hours=1))
    assert resume(ctx, target_id).state is State.PUBLISHED
    assert fake.sessions == 1


def test_processing_is_polled_until_published(ctx: Context, fake: FakePlatform, video: Path) -> None:
    target_id = approved_target(ctx, video)
    fake.processing_polls = 2
    assert publish(ctx, target_id).state is State.PROCESSING
    assert resume(ctx, target_id).state is State.PROCESSING
    assert resume(ctx, target_id).state is State.PUBLISHED
    assert fake.sessions == 1


def test_an_unexpected_error_marks_uncertain_and_is_raised(ctx: Context, fake: FakePlatform, video: Path) -> None:
    target_id = approved_target(ctx, video)
    fake.faults["after_finish"] = RuntimeError("bug")
    with pytest.raises(RuntimeError):
        publish(ctx, target_id)
    assert state(ctx, target_id) is State.UNCERTAIN
    assert reconcile(ctx, target_id).state is State.PUBLISHED


def test_uncertain_and_not_found_waits_for_a_person(ctx: Context, fake: FakePlatform, video: Path) -> None:
    target_id = approved_target(ctx, video)
    fake.faults["before_session"] = PlatformError(ErrorKind.UNCERTAIN, "timeout")
    publish(ctx, target_id)
    assert reconcile(ctx, target_id).state is State.UNCERTAIN
    after = resolve(ctx, target_id)  # the person checked: nothing was posted
    assert after.state is State.DRAFTED and ctx.targets.open_intent(target_id) is None
    with pytest.raises(Refused):  # it needs a new approval
        publish(ctx, target_id)


def test_a_person_can_give_the_id_of_a_post_they_found(ctx: Context, fake: FakePlatform, video: Path) -> None:
    target_id = approved_target(ctx, video)
    fake.faults["after_finish"] = PlatformError(ErrorKind.UNCERTAIN, "timeout")
    publish(ctx, target_id)
    with pytest.raises(Refused, match="no post with that id"):  # a typo would stick for ever
        resolve(ctx, target_id, remote_id="abc")
    fake.faults["readback"] = PlatformError(ErrorKind.TRANSIENT, "offline")
    with pytest.raises(Refused, match="could not look"):
        resolve(ctx, target_id, remote_id=f"{target_id}-s1")
    after = resolve(ctx, target_id, remote_id=f"{target_id}-s1", url="https://fake.example/abc")
    assert (after.state, after.remote_id) == (State.PUBLISHED, f"{target_id}-s1")


# --- crashes: the process dies at each step, then the next run picks up


@pytest.mark.parametrize("step", STEPS)
def test_a_crash_at_any_step_never_uploads_twice(
    ctx: Context, fake: FakePlatform, video: Path, tmp_path: Path, step: str
) -> None:
    target_id = approved_target(ctx, video)
    fake.faults[step] = Crash()
    with pytest.raises(Crash):
        publish(ctx, target_id)
    assert state(ctx, target_id) is State.PUBLISHING
    for _ in range(3):
        tick(ctx, tmp_path / "run.lock")
    assert fake.sessions <= 1 and fake.posts_for(target_id) <= 1
    final = state(ctx, target_id)
    if step in ("before_session", "after_session"):
        assert final is State.UNCERTAIN  # nothing saved: the chain cannot know, so it asks
    else:
        assert final in (State.PUBLISHED, State.VERIFIED)  # the saved session was resumed


def test_approval_is_refused_if_the_target_changed_during_review(ctx: Context, video: Path) -> None:
    target_id = approved_target(ctx, video)
    shown = approval_digest(ctx.request_for(ctx.targets.get(target_id)))
    ctx.targets.write_draft(
        target_id, text="edited meanwhile", title="A title", tags=(), author="x", now=ctx.clock.now()
    )
    with pytest.raises(Refused, match="changed while you were looking"):
        approve(ctx, target_id, shown_digest=shown)
    assert ctx.targets.get(target_id).state is State.DRAFTED


def test_a_file_changed_while_paused_is_never_uploaded(
    ctx: Context, fake: FakePlatform, clock: FixedClock, video: Path
) -> None:
    target_id = approved_target(ctx, video)
    fake.faults["mid_upload"] = PlatformError(ErrorKind.TRANSIENT, "reset")
    publish(ctx, target_id)
    video.write_bytes(video.read_bytes() + b"re-exported")
    clock.advance(timedelta(hours=1))
    after = resume(ctx, target_id)
    assert after.state is State.UNCERTAIN and "changed or cannot be read" in (after.last_error or "")
    assert fake.posts_for(target_id) == 0


def test_approving_an_approved_target_is_refused(ctx: Context, video: Path) -> None:
    target_id = approved_target(ctx, video)
    with pytest.raises(Refused, match="already approved"):
        approve(ctx, target_id)
    assert state(ctx, target_id) is State.APPROVED


def test_an_expired_approval_sends_the_target_back_to_be_approved(ctx: Context, video: Path, clock: FixedClock) -> None:
    target_id = approved_target(ctx, video)
    clock.advance(APPROVAL_LIFETIME)
    with pytest.raises(Refused, match="approve it again"):
        publish(ctx, target_id)
    assert ctx.targets.get(target_id).state is State.DRAFTED
    assert ctx.targets.approved_digest(target_id) is None


def test_tick_shows_where_an_expired_approval_went(
    ctx: Context, video: Path, clock: FixedClock, tmp_path: Path
) -> None:
    target_id = approved_target(ctx, video)
    clock.advance(APPROVAL_LIFETIME)
    (line,) = [ln for ln in tick(ctx, tmp_path / "run.lock") if ln.target_id == target_id]
    assert (line.before, line.after) == (State.APPROVED, State.DRAFTED) and "approve it again" in line.note


def test_a_post_the_platform_cut_is_a_mismatch_at_once(ctx: Context, fake: FakePlatform, video: Path) -> None:
    """Instagram may publish a Reel without its text and say so (config_issue, Oct 5 2026): the person hears it
    when it happens, not half an hour later from the read-back, and the post is never posted again."""
    target_id = approved_target(ctx, video)
    fake.dropped = "Instagram published the Reel without its text"
    after = publish(ctx, target_id)
    assert after.state is State.MISMATCH and after.remote_id == f"{target_id}-s1"
    assert after.last_error == "Instagram published the Reel without its text"
    with pytest.raises(Refused):
        publish(ctx, target_id)
    assert fake.sessions == 1
    said = post_progress(ctx, after, cast(Settings, SimpleNamespace(timezone=None))).said
    assert said == "It is posted, but not exactly as you approved it. Instagram published the Reel without its text."
    assert where_and_why(after) == (after.remote_url, "Instagram published the Reel without its text")


def test_a_cut_post_is_never_left_looking_whole(
    ctx: Context, fake: FakePlatform, video: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Published and its mismatch land together: if the second cannot be written, neither is, the intent stays
    open with its checkpoint, and the next run says it again without posting again."""
    target_id = approved_target(ctx, video)
    fake.dropped = "Instagram published the Reel without its tagged people"
    real = ctx.targets._apply

    def broken(conn: Any, target: Any, event: Event, *rest: Any) -> None:
        if event is Event.MISMATCH:
            raise RuntimeError("disk full")
        real(conn, target, event, *rest)

    monkeypatch.setattr(ctx.targets, "_apply", broken)
    with pytest.raises(RuntimeError):
        publish(ctx, target_id)
    assert state(ctx, target_id) is State.PUBLISHING
    monkeypatch.undo()
    after = resume(ctx, target_id)
    assert after.state is State.MISMATCH and "tagged people" in (after.last_error or "") and fake.sessions == 1


def test_a_mismatch_the_read_back_found_points_to_the_chat(ctx: Context, video: Path) -> None:
    target_id = approved_target(ctx, video)
    publish(ctx, target_id)
    after = ctx.targets.apply(target_id, Event.MISMATCH, ctx.clock.now(), outcome=Outcome(error="text differs"))
    said = post_progress(ctx, after, cast(Settings, SimpleNamespace(timezone=None))).said
    assert said.endswith("Ask about it in the chat.") and "text differs" not in said


def test_the_advice_is_kept_beside_the_reason_and_tick_passes_it_on(
    ctx: Context, fake: FakePlatform, video: Path, tmp_path: Path
) -> None:
    target_id = approved_target(ctx, video, publish_at=ctx.clock.now() + timedelta(hours=1))
    publish(ctx, target_id)  # queued for its time
    fake.faults["mid_upload"] = PlatformError(ErrorKind.INVALID, "HTTP 403: code", advice="Make it private.")
    assert isinstance(ctx.clock, FixedClock)
    ctx.clock.advance(timedelta(hours=1))
    (line,) = [ln for ln in tick(ctx, tmp_path / "run.lock") if ln.target_id == target_id]
    after = ctx.targets.get(target_id)
    assert (after.state, after.last_error, after.last_advice) == (State.FAILED, "HTTP 403: code", "Make it private.")
    assert line.note == "HTTP 403: code For the person: Make it private."
