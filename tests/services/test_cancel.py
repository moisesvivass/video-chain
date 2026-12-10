from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from tests.fakes import FixedClock
from tests.services.conftest import approved_target
from videochain.domain.states import State
from videochain.services.context import Context, Refused
from videochain.services.edit import cancel
from videochain.services.publish import publish
from videochain.services.tick import tick


def test_a_changed_mind_stops_an_approved_target_for_good(ctx: Context, video: Path, tmp_path: Path) -> None:
    target_id = approved_target(ctx, video)
    assert cancel(ctx, target_id).state is State.CANCELLED
    tick(ctx, tmp_path / "run.lock")
    assert ctx.targets.get(target_id).state is State.CANCELLED  # tick never publishes it
    with pytest.raises(Refused, match="cancelled"):
        publish(ctx, target_id)


def test_a_queued_target_can_still_be_cancelled(ctx: Context, video: Path, clock: FixedClock) -> None:
    target_id = approved_target(ctx, video, publish_at=clock.now() + timedelta(days=1))
    assert publish(ctx, target_id).state is State.QUEUED
    assert cancel(ctx, target_id, by="agent").state is State.CANCELLED
    assert ctx.events.for_target(target_id)[-1].detail["by"] == "agent"


def test_what_already_went_out_is_deleted_on_the_network_not_cancelled(ctx: Context, video: Path) -> None:
    target_id = approved_target(ctx, video)
    publish(ctx, target_id)
    with pytest.raises(Refused, match="deleted there"):
        cancel(ctx, target_id)
