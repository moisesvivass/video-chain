"""The post a person found: its id read from the link they paste, or the id itself."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from tests.factories import media
from tests.fake_platform import FakePlatform
from tests.fakes import FixedClock
from tests.services.conftest import make_context
from videochain.domain.models import RemotePost, Sound, Visibility
from videochain.domain.states import Event
from videochain.frontend.found import find_post, post_id
from videochain.frontend.show import InputError
from videochain.services.context import Context
from videochain.store.db import Database


@pytest.mark.parametrize(
    ("platform", "text", "expected"),
    [
        ("youtube", "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("youtube", "https://youtube.com/shorts/dQw4w9WgXcQ?feature=share", "dQw4w9WgXcQ"),
        ("youtube", "https://youtu.be/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("tiktok", "https://www.tiktok.com/@someone/video/7312345678901234567", "7312345678901234567"),
        ("instagram", "17912345678901234", "17912345678901234"),
    ],
)
def test_the_id_is_read_from_a_link_or_taken_as_given(platform: str, text: str, expected: str) -> None:
    assert post_id(platform, text)[0] == expected


@pytest.mark.parametrize(
    ("platform", "text"),
    [
        ("youtube", ""),
        ("youtube", "https://example.com/watch?v=dQw4w9WgXcQ"),
        ("instagram", "https://www.instagram.com/reel/AbCdEf/"),
        ("instagram", "DAbCdEf123x"),  # the short code from a Reel's link, not its id
        ("tiktok", "<script>"),
    ],
)
def test_anything_else_is_refused_in_words(platform: str, text: str) -> None:
    with pytest.raises(InputError):
        post_id(platform, text)


class Instagram(FakePlatform):
    name = "instagram"

    def list_own(self, account_id: str) -> Iterator[RemotePost]:
        assert account_id == "acct"
        yield RemotePost("179001", url="https://www.instagram.com/reel/Other1/")
        yield RemotePost("179002", url="https://www.instagram.com/reel/DAbCdEf123x/")


def interrupted(tmp_path: Path, network: FakePlatform) -> tuple[Context, int]:
    """A target on this network whose upload was interrupted after something was saved."""
    ctx = make_context(Database(tmp_path / "chain.db"), network, FixedClock())
    ctx = replace(ctx, platforms={network.name: network})
    video = tmp_path / "video.mp4"
    video.write_bytes(b"video bytes")
    now = ctx.clock.now()
    post = ctx.posts.add(video, "sha", media(), "", now)
    target = ctx.targets.create(post.id, network.name, "acct", Visibility.PUBLIC, Sound.KEEP, now).id
    ctx.targets.write_draft(target, text="Hi", title="", tags=(), author="person", now=now)
    ctx.targets.approve(target, "digest", now)
    ctx.targets.apply(target, Event.START, now, digest="digest")
    ctx.targets.save_checkpoint(target, {"publish_id": "v_pub_file~v2.1"}, now)
    return ctx, target


def test_an_instagram_link_is_matched_to_the_accounts_own_posts(tmp_path: Path) -> None:
    ctx, target = interrupted(tmp_path, Instagram())
    for link in ("https://www.instagram.com/reel/DAbCdEf123x/?igsh=abc", "https://instagram.com/me/p/DAbCdEf123x"):
        assert find_post(ctx, target, link) == ("179002", "https://www.instagram.com/reel/DAbCdEf123x/")
    with pytest.raises(InputError, match="not among the latest"):
        find_post(ctx, target, "https://www.instagram.com/reel/SomeoneElses/")


def test_a_private_tiktok_post_needs_no_link(tmp_path: Path) -> None:
    tiktok = FakePlatform()
    tiktok.name = "tiktok"
    ctx, target = interrupted(tmp_path, tiktok)
    assert find_post(ctx, target, "") == ("v_pub_file~v2.1", None)
    with pytest.raises(InputError, match="Instagram link"):
        find_post(ctx, target, "https://www.instagram.com/reel/DAbCdEf123x/")
