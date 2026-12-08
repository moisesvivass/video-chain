from __future__ import annotations

from pathlib import Path

import pytest

from tests.factories import media
from videochain.domain.models import Draft, Sound, Visibility
from videochain.domain.states import State
from videochain.recipe.brief import Brief, RecipeError
from videochain.recipe.manual import ManualWriter
from videochain.services.context import Context, NotReady
from videochain.services.draft import draft


class CountingWriter:
    author = "claude"
    frames = 0

    def __init__(self) -> None:
        self.calls = 0

    def write(self, brief: Brief) -> dict[str, Draft]:
        self.calls += 1
        return {name: Draft(0, f"text for {name}", "T") for name in brief.platforms}


def post_with_target(ctx: Context, tmp_path: Path, name: str = "v") -> int:
    video = tmp_path / f"{name}.mp4"
    video.write_bytes(name.encode())
    post = ctx.posts.add(video, name * 64, media(), "My notes", ctx.clock.now())
    ctx.targets.create(post.id, "fake", "acct", Visibility.PUBLIC, Sound.KEEP, ctx.clock.now())
    return post.id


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


def test_a_cancelled_target_gets_no_new_draft(ctx: Context, tmp_path: Path) -> None:
    post_id = post_with_target(ctx, tmp_path)
    (target,) = ctx.targets.for_post(post_id)
    ctx.targets.apply(
        target.id, __import__("videochain.domain.states", fromlist=["Event"]).Event.CANCEL, ctx.clock.now()
    )
    with pytest.raises(NotReady):
        draft(ctx, post_id, ManualWriter(), tmp_path / "work")
