from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.factories import media
from tests.fakes import FixedClock
from videochain.domain.models import MediaInfo, RemotePost
from videochain.services.catalog import catalog, fetch
from videochain.services.context import Context, NotReady
from videochain.store.db import Database
from videochain.store.events import EventLog
from videochain.store.posts import PostRepo
from videochain.store.targets import TargetRepo


class Listing:
    """A platform that lists posts and maybe downloads them."""

    def __init__(self, posts: list[RemotePost]) -> None:
        self.posts = posts

    def list_own(self, account_id: str) -> Iterator[RemotePost]:
        yield from self.posts


class Downloads(Listing):
    def __init__(self, posts: list[RemotePost], file: Path | None) -> None:
        super().__init__(posts)
        self.file = file

    def download(self, account_id: str, remote_id: str, dest: Path) -> Path | None:
        return self.file


def chain(tmp_path: Path, platforms: dict[str, object]) -> Context:
    db = Database(tmp_path / "chain.db")
    return Context(PostRepo(db), TargetRepo(db), EventLog(db), platforms, FixedClock())  # type: ignore[arg-type]


def test_groups_posts_by_length_and_says_where_each_video_is_missing(tmp_path: Path) -> None:
    instagram = Downloads([RemotePost("i1", title="Bread", duration_s=30.0), RemotePost("i2", duration_s=61.0)], None)
    youtube = Listing([RemotePost("y1", title="Bread", duration_s=30.3)])
    masters = tmp_path / "masters"
    masters.mkdir()
    (masters / "bread.mp4").write_bytes(b"x")
    (masters / "other.mp4").write_bytes(b"y")
    probed: list[Path] = []

    def probe(path: Path) -> MediaInfo:
        probed.append(path)
        return media(duration_s=30.1 if path.name == "bread.mp4" else 99.0)

    ctx = chain(tmp_path, {"instagram": instagram, "youtube": youtube, "tiktok": object()})
    accounts = {"instagram": "ig", "youtube": "yt", "tiktok": "tt", "local": "me"}
    videos = catalog(ctx, accounts, masters, probe)

    bread, other = videos
    assert set(bread.posts) == {"instagram", "youtube"} and bread.missing_on == ["tiktok"]
    assert [p.name for p in bread.masters] == ["bread.mp4"]
    assert set(other.posts) == {"instagram"} and other.masters == []
    assert other.missing_on == ["youtube", "tiktok"]
    assert len(probed) == 2  # each master probed once, not once per post


def test_fetch_is_the_fallback_and_says_why_it_cannot(tmp_path: Path) -> None:
    clip = tmp_path / "clip.mp4"
    ctx = chain(tmp_path, {"instagram": Downloads([], clip), "licensed": Downloads([], None), "youtube": Listing([])})
    assert fetch(ctx, "instagram", "ig", "1", tmp_path) == clip
    with pytest.raises(NotReady, match="licensed music"):
        fetch(ctx, "licensed", "x", "1", tmp_path)
    with pytest.raises(NotReady, match="master file"):
        fetch(ctx, "youtube", "yt", "1", tmp_path)
