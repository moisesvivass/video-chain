"""Add a finished video and the platforms it goes to."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

from ..domain.models import Sound, Visibility
from ..media.ffmpeg import video_path
from ..media.prepare import prepare
from ..media.probe import probe, sha256_file
from ..store.records import PostRecord
from .context import Context, post_folder


def add(
    ctx: Context,
    file: Path,
    accounts: Mapping[str, str],
    *,
    notes: str,
    visibility: Visibility,
    sound: Sound,
    work_dir: Path,
    publish_at: datetime | None = None,
) -> PostRecord:
    """The same file added twice is the same post; a platform it already has is left as it is."""
    for name in accounts:
        ctx.platform(name)  # fails early on a platform that is not enabled
    source = video_path(file)
    sha = sha256_file(source)
    now = ctx.clock.now()
    post = ctx.posts.by_hash(sha) or ctx.posts.add(source, sha, probe(source), notes, now)
    have = {(t.platform, t.account_id) for t in ctx.targets.for_post(post.id)}
    prepared: tuple[Path, str] | None = None
    for name, account in accounts.items():
        if (name, account) in have:
            continue
        target = ctx.targets.create(post.id, name, account, visibility, sound, now, publish_at=publish_at)
        if sound is Sound.MUTE:
            if prepared is None:
                muted = prepare(source, sound, post_folder(work_dir, post.id), "video")
                prepared = (muted, sha256_file(muted))
            ctx.targets.set_prepared(target.id, *prepared, now)
    return post
