"""Whatever fails, wherever, however many runs follow: one approval, at most one upload session."""

from __future__ import annotations

import contextlib
import tempfile
from datetime import timedelta
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests.fake_platform import STEPS, Crash, FakePlatform
from tests.fakes import FixedClock
from tests.services.conftest import approved_target, make_context
from videochain.domain.errors import ErrorKind, PlatformError
from videochain.services.context import Context, Refused
from videochain.services.publish import publish
from videochain.services.tick import tick
from videochain.store.db import Database

crash_or_unknown = st.one_of(
    st.just(Crash()),
    st.just(RuntimeError("bug")),
    st.just(PlatformError(ErrorKind.UNCERTAIN, "injected")),
)
any_fault = st.one_of(crash_or_unknown, st.sampled_from(list(ErrorKind)).map(lambda k: PlatformError(k, "injected")))
# Between creating a session and saving it an adapter makes no call (the `Platform.publish` contract),
# so only a crash or a bug can happen there.
fault_at_step = st.one_of(
    st.tuples(st.sampled_from([s for s in STEPS if s != "after_session"]), any_fault),
    st.tuples(st.just("after_session"), crash_or_unknown),
)
plans = st.lists(fault_at_step, max_size=6)


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(plan=plans, runs=st.integers(min_value=1, max_value=5))
def test_at_most_one_upload_session_per_approval(plan: list[tuple[str, BaseException]], runs: int) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        fake, clock = FakePlatform(), FixedClock()
        ctx = make_context(Database(Path(tmp) / "chain.db"), fake, clock)
        video = Path(tmp) / "video.mp4"
        video.write_bytes(b"video bytes")
        target_id = approved_target(ctx, video)
        pending = list(plan)

        def arm() -> None:
            if pending:
                step, exc = pending.pop(0)
                fake.faults[step] = exc

        arm()
        with contextlib.suppress(Crash, RuntimeError, Refused):
            publish(ctx, target_id)
        for _ in range(runs):
            arm()
            clock.advance(timedelta(hours=2))
            with contextlib.suppress(Crash):
                tick(ctx, Path(tmp) / "run.lock")
        ctx.posts.db.close()

        assert fake.sessions <= 1
        assert fake.posts_for(target_id) <= 1


@pytest.mark.parametrize("step", STEPS)
def test_crash_inside_tick_is_recovered_by_the_next_tick(
    ctx: Context, fake: FakePlatform, clock: FixedClock, video: Path, tmp_path: Path, step: str
) -> None:
    target_id = approved_target(ctx, video, publish_at=clock.now() + timedelta(minutes=5))
    publish(ctx, target_id)  # queued
    clock.advance(timedelta(minutes=5))
    fake.faults[step] = Crash()
    with pytest.raises(Crash):
        tick(ctx, tmp_path / "run.lock")
    tick(ctx, tmp_path / "run.lock")  # the lock was released when the first run died
    assert fake.sessions <= 1 and fake.posts_for(target_id) <= 1
