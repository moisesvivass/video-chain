from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from tests.factories import media
from tests.fake_platform import FakePlatform
from tests.fakes import FixedClock
from videochain.domain.models import Sound, Visibility
from videochain.media.probe import sha256_file
from videochain.services.approve import approve
from videochain.services.context import Context
from videochain.store.db import Database
from videochain.store.events import EventLog
from videochain.store.posts import PostRepo
from videochain.store.targets import TargetRepo


def make_context(db: Database, fake: FakePlatform, clock: FixedClock) -> Context:
    return Context(PostRepo(db), TargetRepo(db), EventLog(db), {"fake": fake}, clock)


def new_target(ctx: Context, video: Path, *, publish_at: datetime | None = None) -> int:
    """A post for this file (added once) and a fresh target on the fake platform."""
    now = ctx.clock.now()
    post = ctx.posts.by_hash(sha := sha256_file(video)) or ctx.posts.add(video, sha, media(), "My notes", now)
    return ctx.targets.create(post.id, "fake", "acct", Visibility.PUBLIC, Sound.KEEP, now, publish_at=publish_at).id


def approved_target(ctx: Context, video: Path, *, publish_at: datetime | None = None, title: str = "A title") -> int:
    target_id = new_target(ctx, video, publish_at=publish_at)
    ctx.targets.write_draft(target_id, text="A caption", title=title, tags=(), author="person", now=ctx.clock.now())
    approve(ctx, target_id)
    return target_id


@pytest.fixture
def fake() -> FakePlatform:
    return FakePlatform()


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock()


@pytest.fixture
def ctx(tmp_path: Path, fake: FakePlatform, clock: FixedClock) -> Context:
    return make_context(Database(tmp_path / "chain.db"), fake, clock)


@pytest.fixture
def video(tmp_path: Path) -> Path:
    path = tmp_path / "video.mp4"
    path.write_bytes(b"video bytes")
    return path
