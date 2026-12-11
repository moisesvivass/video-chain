"""No target gets stuck, and none wakes up weeks later: each way out the audit of Dec 10 2026 found missing."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from tests.fake_platform import FakePlatform
from tests.fakes import FixedClock
from tests.services.conftest import approved_target
from videochain.domain.errors import ErrorKind, PlatformError
from videochain.domain.gate import APPROVAL_LIFETIME
from videochain.domain.models import Sound, Visibility
from videochain.domain.states import Event, State
from videochain.services.add import add
from videochain.services.approve import approve
from videochain.services.context import Context, HasProblems, Refused
from videochain.services.edit import cancel
from videochain.services.publish import PROCESSING_LIMIT, publish, resolve
from videochain.services.tick import tick
from videochain.store.targets import NotEditable

SIGNED_OUT = PlatformError(ErrorKind.AUTH, "the sign-in ended")


def paused(ctx: Context, fake: FakePlatform, video: Path, step: str) -> int:
    target_id = approved_target(ctx, video)
    fake.faults[step] = SIGNED_OUT
    assert publish(ctx, target_id).state is State.PAUSED
    return target_id


def again(ctx: Context, video: Path, tmp_path: Path, visibility: Visibility = Visibility.PUBLIC) -> None:
    add(ctx, video, {"fake": "acct"}, notes="", visibility=visibility, sound=Sound.KEEP, work_dir=tmp_path)


def test_a_paused_post_is_not_sent_weeks_later(
    ctx: Context, fake: FakePlatform, clock: FixedClock, video: Path, tmp_path: Path
) -> None:
    target_id = paused(ctx, fake, video, "before_session")
    clock.advance(APPROVAL_LIFETIME)
    tick(ctx, tmp_path / "run.lock")
    target = ctx.targets.get(target_id)
    assert target.state is State.DRAFTED and "too old" in (target.last_error or "")
    assert fake.sessions == 0 and ctx.targets.approved_digest(target_id) is None
    approve(ctx, target_id)  # and the person can still say yes again
    assert publish(ctx, target_id).state is State.PUBLISHED


def test_a_half_sent_post_is_not_finished_weeks_later(
    ctx: Context, fake: FakePlatform, clock: FixedClock, video: Path, tmp_path: Path
) -> None:
    target_id = paused(ctx, fake, video, "mid_upload")
    clock.advance(APPROVAL_LIFETIME)
    tick(ctx, tmp_path / "run.lock")
    assert ctx.targets.get(target_id).state is State.UNCERTAIN and fake.posts_for(target_id) == 0


def test_a_paused_post_can_be_cancelled(ctx: Context, fake: FakePlatform, video: Path) -> None:
    target_id = paused(ctx, fake, video, "before_session")
    assert cancel(ctx, target_id).state is State.CANCELLED
    assert ctx.targets.open_intent(target_id) is None


def test_cancel_never_frees_an_upload_that_sent_something(ctx: Context, fake: FakePlatform, video: Path) -> None:
    """Even when another run sent it between `cancel` looking and writing."""
    target_id = paused(ctx, fake, video, "mid_upload")
    with pytest.raises(NotEditable):
        ctx.targets.apply(target_id, Event.CANCEL, ctx.clock.now())
    assert ctx.targets.open_intent(target_id) is not None


def test_new_notes_replace_the_old_ones(ctx: Context, video: Path, tmp_path: Path) -> None:
    approved_target(ctx, video)  # the post exists, with its first notes
    post = add(ctx, video, {"fake": "acct"}, notes="New", visibility=None, sound=Sound.KEEP, work_dir=tmp_path)
    assert post.notes == "New"
    again(ctx, video, tmp_path)  # added with none: the notes stay
    assert ctx.posts.get(post.id).notes == "New"


def test_cancelling_a_half_sent_post_stops_it_and_asks_the_person(
    ctx: Context, fake: FakePlatform, video: Path, tmp_path: Path
) -> None:
    target_id = paused(ctx, fake, video, "mid_upload")
    assert cancel(ctx, target_id).state is State.UNCERTAIN
    tick(ctx, tmp_path / "run.lock")
    assert fake.posts_for(target_id) == 0  # nothing continues it
    resolve(ctx, target_id)
    assert cancel(ctx, target_id).state is State.CANCELLED


def test_a_cancelled_post_starts_over_when_the_video_is_added_again(
    ctx: Context, fake: FakePlatform, video: Path, tmp_path: Path
) -> None:
    target_id = approved_target(ctx, video)
    cancel(ctx, target_id)
    again(ctx, video, tmp_path, Visibility.PRIVATE)
    target = ctx.targets.get(target_id)
    assert (target.state, target.visibility) == (State.NEW, Visibility.PRIVATE)
    with pytest.raises(Refused):  # the old approval is gone
        publish(ctx, target_id)
    ctx.targets.write_draft(target_id, text="New", title="New", tags=(), author="person", now=ctx.clock.now())
    approve(ctx, target_id)
    assert publish(ctx, target_id).state is State.PUBLISHED and fake.posts_for(target_id) == 1


def test_a_video_that_was_moved_goes_out_from_its_new_place(
    ctx: Context, fake: FakePlatform, video: Path, tmp_path: Path
) -> None:
    target_id = approved_target(ctx, video)
    moved = video.rename(tmp_path / "renamed.mp4")
    with pytest.raises(Refused, match="add the video again"):
        publish(ctx, target_id)
    again(ctx, moved, tmp_path)
    assert publish(ctx, target_id).state is State.PUBLISHED  # the same bytes, so the approval still holds
    assert fake.sent[-1].file == moved


def test_processing_for_a_day_asks_whether_the_post_is_there(
    ctx: Context, fake: FakePlatform, clock: FixedClock, video: Path, tmp_path: Path
) -> None:
    target_id = approved_target(ctx, video)
    fake.processing_polls = 10
    assert publish(ctx, target_id).state is State.PROCESSING
    clock.advance(PROCESSING_LIMIT)
    tick(ctx, tmp_path / "run.lock")
    assert ctx.targets.get(target_id).state is State.PROCESSING
    clock.advance(timedelta(minutes=1))
    tick(ctx, tmp_path / "run.lock")
    target = ctx.targets.get(target_id)  # the same tick then looks for it, and here it is found
    assert target.state in (State.PUBLISHED, State.VERIFIED) and fake.posts_for(target_id) == 1


def test_a_post_approved_for_one_account_never_goes_out_on_another(
    ctx: Context, fake: FakePlatform, video: Path
) -> None:
    target_id = approved_target(ctx, video)
    reconnected = replace(ctx, accounts={"fake": "other"})
    with pytest.raises(HasProblems, match="connected to another account"):
        publish(reconnected, target_id)
    assert fake.sent == []
    assert publish(replace(ctx, accounts={"fake": "acct"}), target_id).state is State.PUBLISHED
