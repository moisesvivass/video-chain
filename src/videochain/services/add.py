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
from .context import Context, Refused, post_folder, refuse_unknown_options, visibility_on


def add(
    ctx: Context,
    file: Path,
    accounts: Mapping[str, str],
    *,
    notes: str,
    visibility: Visibility | None,
    sound: Sound,
    work_dir: Path,
    publish_at: datetime | None = None,
    defaults: Mapping[str, Mapping[str, str]] | None = None,
    options: Mapping[str, Mapping[str, str]] | None = None,
) -> PostRecord:
    """The same file added twice is the same post; a platform it already has is left as it is.

    `defaults` and `options` hold each platform's options by platform name, for example the Pinterest
    board: the person's usual ones from the settings file, and the ones for this video, which win. With no
    `visibility`, each platform gets its most private one (private on YouTube, public on Instagram)."""
    stray = sorted(set(options or {}) - set(accounts))
    if stray:
        raise Refused(f"options for {', '.join(stray)}, which this video is not going to ({', '.join(accounts)})")
    chosen = {name: {**(defaults or {}).get(name, {}), **(options or {}).get(name, {})} for name in accounts}
    # fails early on a platform that is not enabled, or on a visibility it does not offer
    visible = {name: visibility_on(ctx, name, visibility) for name in accounts}
    for name in accounts:
        usual = (defaults or {}).get(name, {})
        refuse_unknown_options(ctx, name, usual, where=f", in [platforms.{name}.options] of the settings file")
        refuse_unknown_options(ctx, name, chosen[name])
    source = video_path(file)
    sha = sha256_file(source)
    now = ctx.clock.now()
    post = ctx.posts.by_hash(sha) or ctx.posts.add(source, sha, probe(source), notes, now)
    have = {(t.platform, t.account_id) for t in ctx.targets.for_post(post.id)}
    prepared: tuple[Path, str] | None = None
    for name, account in accounts.items():
        if (name, account) in have:
            continue
        target = ctx.targets.create(
            post.id, name, account, visible[name], sound, now, publish_at=publish_at, options=chosen[name]
        )
        if sound is Sound.MUTE:
            if prepared is None:
                muted = prepare(source, sound, post_folder(work_dir, post.id), "video")
                prepared = (muted, sha256_file(muted))
            ctx.targets.set_prepared(target.id, *prepared, now)
    return post
