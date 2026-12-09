"""Per-target options: they reach the adapter, they are part of what is approved, and they can be changed."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.fake_platform import FakePlatform
from tests.services.conftest import approved_target
from videochain.domain.models import Sound, Visibility
from videochain.domain.states import State
from videochain.services.add import add
from videochain.services.approve import approve
from videochain.services.context import Context, Refused
from videochain.services.edit import edit
from videochain.services.publish import publish


def add_with(ctx: Context, clip: Path, tmp_path: Path, **options: dict[str, dict[str, str]]) -> int:
    post = add(
        ctx,
        clip,
        {"fake": "acct"},
        notes="",
        visibility=Visibility.PRIVATE,
        sound=Sound.KEEP,
        work_dir=tmp_path,
        **options,
    )
    (target,) = ctx.targets.for_post(post.id)
    return target.id


def test_the_video_options_add_to_the_usual_ones_and_win(ctx: Context, clip: Path, tmp_path: Path) -> None:
    target_id = add_with(
        ctx, clip, tmp_path, defaults={"fake": {"color": "red", "size": "big"}}, options={"fake": {"color": "blue"}}
    )
    assert ctx.targets.get(target_id).options == {"color": "blue", "size": "big"}


def test_options_for_a_platform_the_video_is_not_going_to_are_refused(ctx: Context, clip: Path, tmp_path: Path) -> None:
    with pytest.raises(Refused, match="options for pinterest, which this video is not going to"):
        add_with(ctx, clip, tmp_path, options={"pinterest": {"board_id": "1"}})
    assert ctx.posts.all() == []


def test_an_unknown_option_is_refused_when_added(ctx: Context, clip: Path, tmp_path: Path) -> None:
    with pytest.raises(Refused, match="fake: there is no option 'colour' here"):
        add_with(ctx, clip, tmp_path, options={"fake": {"colour": "red"}})


def test_the_approved_options_are_the_ones_the_platform_receives(ctx: Context, fake: FakePlatform, video: Path) -> None:
    target_id = approved_target(ctx, video)
    edit(ctx, target_id, set_options={"color": "blue"})
    approve(ctx, target_id)
    publish(ctx, target_id)
    assert fake.sent[-1].options == {"color": "blue"}


def test_changing_an_option_after_approval_voids_it(ctx: Context, fake: FakePlatform, video: Path) -> None:
    target_id = approved_target(ctx, video)
    edit(ctx, target_id, set_options={"color": "blue"})
    with pytest.raises(Refused):
        publish(ctx, target_id)  # changing an option voided the approval
    assert fake.sessions == 0 and ctx.targets.get(target_id).state is State.DRAFTED


def test_an_edit_that_changes_no_option_keeps_the_approval(ctx: Context, video: Path) -> None:
    target_id = approved_target(ctx, video)
    edit(ctx, target_id, remove_options=("color",))  # there was no such option
    assert ctx.targets.get(target_id).state is State.APPROVED


def test_options_are_set_and_removed_one_by_one(ctx: Context, video: Path) -> None:
    target_id = approved_target(ctx, video)
    edit(ctx, target_id, set_options={"color": "red", "size": "big"})
    after = edit(ctx, target_id, set_options={"color": "blue"}, remove_options=("size",))
    assert after.options == {"color": "blue"}


def test_an_unknown_option_is_refused_when_edited_and_the_approval_stays(ctx: Context, video: Path) -> None:
    target_id = approved_target(ctx, video)
    with pytest.raises(Refused, match="there is no option 'colour' here"):
        edit(ctx, target_id, set_options={"colour": "red"})
    assert ctx.targets.get(target_id).state is State.APPROVED


def test_a_refused_option_leaves_the_new_title_unwritten(ctx: Context, video: Path) -> None:
    target_id = approved_target(ctx, video)
    with pytest.raises(Refused):
        edit(ctx, target_id, title="Another title", set_options={"colour": "red"})
    target = ctx.targets.get(target_id)
    assert target.state is State.APPROVED and ctx.targets.draft(target_id).title == "A title"  # type: ignore[union-attr]


def test_one_edit_of_several_settings_is_one_change(ctx: Context, video: Path) -> None:
    target_id = approved_target(ctx, video)
    before = len(ctx.events.for_target(target_id))
    edit(ctx, target_id, visibility=Visibility.UNLISTED, set_options={"color": "red"})
    assert len(ctx.events.for_target(target_id)) == before + 1
