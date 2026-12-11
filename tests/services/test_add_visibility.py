"""Who can see a new post: the person's choice when the platform offers it, else its most private one."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from tests.fake_platform import FakePlatform
from videochain.domain.models import Sound, Visibility
from videochain.services.add import add
from videochain.services.approve import approve
from videochain.services.context import Context, Refused
from videochain.services.edit import edit
from videochain.services.publish import publish


def added(ctx: Context, clip: Path, tmp_path: Path, visibility: Visibility | None) -> Visibility:
    post = add(ctx, clip, {"fake": "acct"}, notes="", visibility=visibility, sound=Sound.KEEP, work_dir=tmp_path)
    (target,) = ctx.targets.for_post(post.id)
    return target.visibility


def only(fake: FakePlatform, *offered: Visibility) -> None:
    fake.capabilities = replace(fake.capabilities, visibilities=frozenset(offered))


def test_with_no_choice_the_post_is_as_private_as_the_platform_allows(
    ctx: Context, fake: FakePlatform, clip: Path, tmp_path: Path
) -> None:
    assert added(ctx, clip, tmp_path, None) is Visibility.PRIVATE


def test_a_platform_with_only_public_posts_gets_public(
    ctx: Context, fake: FakePlatform, clip: Path, tmp_path: Path
) -> None:
    only(fake, Visibility.PUBLIC)
    assert added(ctx, clip, tmp_path, None) is Visibility.PUBLIC


def test_unlisted_is_more_private_than_public(ctx: Context, fake: FakePlatform, clip: Path, tmp_path: Path) -> None:
    only(fake, Visibility.PUBLIC, Visibility.UNLISTED)
    assert added(ctx, clip, tmp_path, None) is Visibility.UNLISTED


def test_a_chosen_visibility_the_platform_lacks_is_refused_before_anything_is_saved(
    ctx: Context, fake: FakePlatform, clip: Path, tmp_path: Path
) -> None:
    only(fake, Visibility.PUBLIC)
    with pytest.raises(Refused, match="fake: private is not available here \\(only: public\\)"):
        added(ctx, clip, tmp_path, Visibility.PRIVATE)
    assert ctx.posts.all() == []


def test_a_chosen_visibility_is_kept(ctx: Context, fake: FakePlatform, clip: Path, tmp_path: Path) -> None:
    assert added(ctx, clip, tmp_path, Visibility.UNLISTED) is Visibility.UNLISTED


def test_edit_refuses_a_visibility_the_platform_lacks_before_writing(
    ctx: Context, fake: FakePlatform, clip: Path, tmp_path: Path
) -> None:
    only(fake, Visibility.PUBLIC)
    added(ctx, clip, tmp_path, None)
    (target,) = ctx.targets.for_post(ctx.posts.all()[0].id)
    with pytest.raises(Refused, match="fake: private is not available here"):
        edit(ctx, target.id, visibility=Visibility.PRIVATE)
    assert ctx.targets.get(target.id).visibility is Visibility.PUBLIC


def test_the_same_file_added_again_with_the_same_settings_changes_nothing(
    ctx: Context, clip: Path, tmp_path: Path
) -> None:
    first = add(ctx, clip, {"fake": "acct"}, notes="", visibility=None, sound=Sound.KEEP, work_dir=tmp_path)
    again = add(ctx, clip, {"fake": "acct"}, notes="", visibility=None, sound=Sound.KEEP, work_dir=tmp_path)
    assert again.id == first.id and len(ctx.targets.for_post(first.id)) == 1


def test_the_same_file_added_again_with_another_visibility_is_refused_not_ignored(
    ctx: Context, clip: Path, tmp_path: Path
) -> None:
    add(ctx, clip, {"fake": "acct"}, notes="", visibility=Visibility.PRIVATE, sound=Sound.KEEP, work_dir=tmp_path)
    with pytest.raises(Refused, match="already goes to fake as target 1, with a different visibility"):
        add(ctx, clip, {"fake": "acct"}, notes="", visibility=Visibility.PUBLIC, sound=Sound.KEEP, work_dir=tmp_path)
    assert ctx.targets.get(1).visibility is Visibility.PRIVATE


def test_a_finished_target_is_not_sent_to_edit(ctx: Context, clip: Path, tmp_path: Path) -> None:
    add(ctx, clip, {"fake": "acct"}, notes="", visibility=Visibility.PRIVATE, sound=Sound.KEEP, work_dir=tmp_path)
    ctx.targets.write_draft(1, text="Hi", title="", tags=(), author="person", now=ctx.clock.now())
    approve(ctx, 1)
    publish(ctx, 1)
    with pytest.raises(Refused, match="it is published, so it can no longer change"):
        add(ctx, clip, {"fake": "acct"}, notes="", visibility=Visibility.PUBLIC, sound=Sound.KEEP, work_dir=tmp_path)
