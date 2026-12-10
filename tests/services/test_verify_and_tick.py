from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from tests.factories import NOW, request
from tests.fake_platform import FakePlatform
from tests.fakes import FixedClock
from tests.services.conftest import approved_target, new_target
from videochain.domain.compare import compared, differences
from videochain.domain.errors import ErrorKind, PlatformError
from videochain.domain.models import RemotePost, Visibility
from videochain.domain.states import State
from videochain.frontend.calls import NOT_CHECKED, state_label
from videochain.services.context import Context, Refused
from videochain.services.edit import retry
from videochain.services.publish import publish
from videochain.services.tick import advance, publish_step, tick
from videochain.services.verify import VERIFY_WINDOW, accept, verify
from videochain.store.lock import Busy, runner_lock

ALL = frozenset({"title", "text", "visibility", "publish_at", "duration_s"})


def test_verify_a_matching_post(ctx: Context, video: Path) -> None:
    target_id = approved_target(ctx, video)
    publish(ctx, target_id)
    assert verify(ctx, target_id).state is State.VERIFIED


def test_a_difference_is_a_mismatch_only_after_the_window(
    ctx: Context, fake: FakePlatform, clock: FixedClock, video: Path
) -> None:
    target_id = approved_target(ctx, video)
    remote_id = publish(ctx, target_id).remote_id
    assert remote_id is not None
    fake.edit_remote(remote_id, title="Something else")
    assert verify(ctx, target_id).state is State.PUBLISHED  # maybe the platform is just slow
    clock.advance(VERIFY_WINDOW)
    after = verify(ctx, target_id)
    assert after.state is State.MISMATCH and "title" in (after.last_error or "")
    assert accept(ctx, target_id).state is State.VERIFIED


def test_differences_ignore_whitespace_and_fields_not_read_back() -> None:
    req = request()
    post = RemotePost("1", title="A  title ", text="A caption\n", visibility=Visibility.PUBLIC)
    assert differences(req, post, frozenset({"title", "text"}), NOW) == []
    assert differences(req, post, ALL, NOW) == ["visibility is public, approved private"]


def test_visibility_is_not_compared_before_a_scheduled_time() -> None:
    req = request(publish_at=NOW + timedelta(days=1))
    post = RemotePost("1", visibility=Visibility.PUBLIC, publish_at=NOW + timedelta(days=1))
    assert differences(req, post, ALL, NOW) == []


def test_tick_refuses_to_run_twice_at_once(ctx: Context, tmp_path: Path) -> None:
    lock = tmp_path / "run.lock"
    with runner_lock(lock), pytest.raises(Busy):
        tick(ctx, lock)


def test_tick_reports_every_target_and_keeps_going(
    ctx: Context, fake: FakePlatform, clock: FixedClock, tmp_path: Path
) -> None:
    ids = []
    for name in ("a", "b"):
        video = tmp_path / f"{name}.mp4"
        video.write_bytes(name.encode())
        ids.append(approved_target(ctx, video, publish_at=ctx.clock.now() + timedelta(minutes=1)))
        publish(ctx, ids[-1])
    fake.faults["before_session"] = RuntimeError("bug on the first one")
    clock.advance(timedelta(minutes=1))
    lines = tick(ctx, tmp_path / "run.lock")
    by_id = {line.target_id: line for line in lines if line.before is State.QUEUED}
    assert by_id[ids[0]].after is State.UNCERTAIN and by_id[ids[0]].note == "unexpected RuntimeError"
    assert by_id[ids[1]].after is State.PUBLISHED


def test_advance_takes_one_target_through_the_same_steps_as_tick(ctx: Context, fake: FakePlatform, video: Path) -> None:
    target_id = approved_target(ctx, video)
    fake.processing_polls = 1
    assert advance(ctx, target_id).state is State.PROCESSING  # starts the upload
    assert advance(ctx, target_id).state is State.PUBLISHED  # continues it: no "not approved" refusal
    assert advance(ctx, target_id).state is State.VERIFIED  # reads it back
    assert fake.sessions == 1


def test_advance_refuses_a_target_that_is_not_approved(ctx: Context, video: Path) -> None:
    target_id = new_target(ctx, video)
    ctx.targets.write_draft(target_id, text="A caption", title="A title", tags=(), author="person", now=ctx.clock.now())
    with pytest.raises(Refused, match="not approved yet"):
        advance(ctx, target_id)


def test_publish_step_reads_a_new_post_back_at_once(ctx: Context, fake: FakePlatform, video: Path) -> None:
    after, note = publish_step(ctx, approved_target(ctx, video))
    assert after.state is State.VERIFIED and note == ""


def test_a_failed_read_back_keeps_the_post_published_and_says_so(ctx: Context, fake: FakePlatform, video: Path) -> None:
    fake.faults["readback"] = PlatformError(ErrorKind.TRANSIENT, "timed out")
    after, note = publish_step(ctx, approved_target(ctx, video))
    assert after.state is State.PUBLISHED
    assert "timed out" in note and "tick" in note


def test_verify_says_what_it_compared(ctx: Context, video: Path) -> None:
    target_id = approved_target(ctx, video)
    publish(ctx, target_id)
    verify(ctx, target_id)
    (event,) = [e for e in ctx.events.for_target(target_id) if e.kind == "verified"]
    assert event.detail["checked"] == ["text", "title", "visibility"]


def test_a_post_that_cannot_be_read_back_says_nothing_was_compared(
    ctx: Context, fake: FakePlatform, video: Path
) -> None:
    target_id = approved_target(ctx, video)
    remote_id = publish(ctx, target_id).remote_id
    assert remote_id is not None
    fake.posts[remote_id] = RemotePost(remote_id)  # like a private TikTok post
    assert verify(ctx, target_id).state is State.VERIFIED
    (event,) = [e for e in ctx.events.for_target(target_id) if e.kind == "verified"]
    assert event.detail["checked"] == []


def test_retry_sends_a_failed_target_back_to_drafted(ctx: Context, fake: FakePlatform, video: Path) -> None:
    target_id = approved_target(ctx, video)
    with pytest.raises(Refused, match="only a failed target"):
        retry(ctx, target_id)
    fake.faults["before_session"] = PlatformError(ErrorKind.INVALID, "the account must be private")
    assert publish_step(ctx, target_id)[0].state is State.FAILED
    assert retry(ctx, target_id).state is State.DRAFTED
    assert ctx.targets.draft(target_id) is not None


def test_tick_starts_an_approved_target(ctx: Context, video: Path, tmp_path: Path) -> None:
    """`approve` says "or let `videochain tick` do it": a scheduled post depends on it."""
    target_id = approved_target(ctx, video)
    lines = tick(ctx, tmp_path / "run.lock")
    assert next((line.before, line.after) for line in lines) == (State.APPROVED, State.PUBLISHED)
    assert ctx.targets.get(target_id).state is State.VERIFIED  # the same run verified it


def test_a_post_the_network_will_not_show_back_is_live_not_verified(
    ctx: Context, fake: FakePlatform, video: Path
) -> None:
    """A private TikTok post cannot be read back: it is not called verified when nothing was compared."""
    fake.capabilities = replace(fake.capabilities, readback_fields=frozenset())
    target_id = approved_target(ctx, video)
    publish(ctx, target_id)
    after = verify(ctx, target_id)
    assert after.state is State.VERIFIED and state_label(ctx, after) == NOT_CHECKED


def test_a_time_is_not_counted_as_checked_when_none_was_scheduled() -> None:
    post = RemotePost("1", publish_at=NOW)
    assert compared(request(), post, frozenset({"publish_at"}), NOW) == []
