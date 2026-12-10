"""Add a finished video and the platforms it goes to."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

from ..domain.models import Sound, Visibility
from ..domain.states import EDITABLE, State
from ..media.ffmpeg import video_path
from ..media.prepare import prepare
from ..media.probe import probe, sha256_file
from ..store.records import PostRecord, TargetRecord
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
    """The same file added twice is the same post; a platform it already has is left as it is, and asking it
    for different settings is refused, so a change never goes unnoticed: `edit` changes a target.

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
    existing = {(t.platform, t.account_id): t for t in ctx.targets.for_post(post.id)}
    for name, account in accounts.items():
        if (name, account) in existing:
            chosen_vis = visible[name] if visibility is not None else None
            _refuse_changes(existing[name, account], chosen_vis, publish_at, sound, (options or {}).get(name, {}))
    have = set(existing)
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


def _refuse_changes(
    target: TargetRecord,
    visibility: Visibility | None,
    publish_at: datetime | None,
    sound: Sound,
    options: Mapping[str, str],
) -> None:
    """What this `add` asks of a target that exists, compared with what it has; what it left to the defaults
    is not compared. Keeping the sound is the default, so only asking to mute is compared."""
    changed = [
        name
        for name, differs in (
            ("visibility", visibility is not None and visibility is not target.visibility),
            ("time", publish_at is not None and publish_at != target.publish_at),
            ("sound", sound is Sound.MUTE and target.sound is not Sound.MUTE),
            ("options", any(target.options.get(k) != v for k, v in options.items())),
        )
        if differs
    ]
    if changed:
        fix = (
            "change that target with edit"
            if target.state is State.NEW or target.state in EDITABLE
            else f"it is {target.state.value}, so it can no longer change"
        )
        raise Refused(
            f"this video already goes to {target.platform} as target {target.id}, with a different "
            f"{' and '.join(changed)}: {fix}; nothing was added"
        )
