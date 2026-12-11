from __future__ import annotations

from pathlib import Path

import pytest

from tests.services.conftest import new_target
from videochain.domain.models import Draft
from videochain.domain.states import State
from videochain.recipe.brief import Brief, RecipeError
from videochain.recipe.manual import ManualWriter
from videochain.services.context import Context, NotReady
from videochain.services.draft import draft


class CountingWriter:
    author = "claude"
    frames = 0
    metered = True

    def __init__(self) -> None:
        self.calls = 0

    def write(self, brief: Brief) -> dict[str, Draft]:
        self.calls += 1
        return {name: Draft(0, f"text for {name}", "T") for name in brief.platforms}


def post_with_target(ctx: Context, tmp_path: Path, name: str = "v") -> int:
    video = tmp_path / f"{name}.mp4"
    video.write_bytes(name.encode())
    return ctx.targets.get(new_target(ctx, video)).post_id


def test_drafts_every_target_of_the_post(ctx: Context, tmp_path: Path) -> None:
    post_id = post_with_target(ctx, tmp_path)
    written = draft(ctx, post_id, ManualWriter(), tmp_path / "work")
    ((target_id, version),) = ((k, v.version) for k, v in written.items())
    assert version == 1 and ctx.targets.get(target_id).state is State.DRAFTED


def test_the_daily_cap_stops_the_ai_writer_before_it_is_called(ctx: Context, tmp_path: Path) -> None:
    writer = CountingWriter()
    draft(ctx, post_with_target(ctx, tmp_path, "a"), writer, tmp_path / "work", daily_cap=1)
    with pytest.raises(RecipeError, match="daily cap"):
        draft(ctx, post_with_target(ctx, tmp_path, "b"), writer, tmp_path / "work", daily_cap=1)
    assert writer.calls == 1


def test_a_failed_paid_call_still_counts(ctx: Context, tmp_path: Path) -> None:
    """Claude declining, or an answer cut short, was still paid for: retrying must not be free."""

    class Failing(CountingWriter):
        def write(self, brief: Brief) -> dict[str, Draft]:
            super().write(brief)
            raise RecipeError("the answer was cut short")

    writer = Failing()
    post_id = post_with_target(ctx, tmp_path)
    for _ in range(2):
        with pytest.raises(RecipeError, match="cut short"):
            draft(ctx, post_id, writer, tmp_path / "work", daily_cap=2)
    with pytest.raises(RecipeError, match="daily cap"):
        draft(ctx, post_id, writer, tmp_path / "work", daily_cap=2)
    assert writer.calls == 2


def test_a_cancelled_target_gets_no_new_draft(ctx: Context, tmp_path: Path) -> None:
    post_id = post_with_target(ctx, tmp_path)
    (target,) = ctx.targets.for_post(post_id)
    ctx.targets.apply(
        target.id, __import__("videochain.domain.states", fromlist=["Event"]).Event.CANCEL, ctx.clock.now()
    )
    with pytest.raises(NotReady):
        draft(ctx, post_id, ManualWriter(), tmp_path / "work")


def test_a_text_already_written_is_kept(ctx: Context, tmp_path: Path) -> None:
    """Seen live on Dec 11 2026: adding a network to a video and drafting again undid the text of the first one."""
    post_id = post_with_target(ctx, tmp_path)
    (target,) = ctx.targets.for_post(post_id)
    ctx.targets.write_draft(target.id, text="Mine", title="T", tags=(), author="person", now=ctx.clock.now())
    assert draft(ctx, post_id, ManualWriter(), tmp_path / "work") == {}
    kept = ctx.targets.draft(target.id)
    assert kept is not None and kept.text == "Mine"
