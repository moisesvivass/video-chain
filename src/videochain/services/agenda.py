"""What needs doing, in one look. Built for an agent that works on its own schedule (a routine in Duet, Muse,
Grok Bot, Dots or any other) and reaches the chain with nobody watching: it has to tell, from one read-only
call, which videos are new, which posts wait for the person, which ones are on their way, and which ones ended
since it last looked, so it can do its part and report back without asking twice.

Nothing here writes or sends anything. The agent still adds and edits through the usual calls, and only the
person approves."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..domain.states import State
from ..store.records import TargetRecord
from .context import Context

WRITE = (State.NEW,)
APPROVE = (State.DRAFTED,)
COMING = (State.APPROVED, State.QUEUED)
WORKING = (State.PUBLISHING, State.PROCESSING)
PERSON = (State.UNCERTAIN, State.MISMATCH)
ENDED = (State.PUBLISHED, State.VERIFIED, State.FAILED)


@dataclass(frozen=True)
class Agenda:
    """Targets by what they wait for. A target is in one list only."""

    as_of: datetime
    new_videos: tuple[Path, ...]  # in the videos folder and never added
    to_write: tuple[TargetRecord, ...]  # added, no text yet
    to_approve: tuple[TargetRecord, ...]  # text written: only the person's yes is missing
    coming: tuple[TargetRecord, ...]  # approved, waiting for their time or for the next send
    working: tuple[TargetRecord, ...]  # uploading or being processed by the network
    needs_person: tuple[TargetRecord, ...]  # only the person can settle these (and a sign-in that ran out)
    ended: tuple[TargetRecord, ...]  # published, verified or failed since `since` (everything when no `since`)

    @property
    def empty(self) -> bool:
        return not any(
            (self.new_videos, self.to_write, self.to_approve, self.coming, self.working, self.needs_person, self.ended)
        )


def agenda(
    ctx: Context,
    videos: Iterable[Path],
    fingerprint: Callable[[Path], str],
    since: datetime | None = None,
) -> Agenda:
    """Everything the chain knows, sorted by what it waits for. `videos` are the files in the videos folder;
    `fingerprint` (the file's sha256) is only called for a file whose size matches a video already added, so a
    renamed or moved copy is not offered again and a folder of large files is not read through on every look."""
    posts = ctx.posts.all()
    known_paths = {_same(post.source_path) for post in posts}
    sizes = {post.media.size_bytes for post in posts}
    hashes = {post.source_sha256 for post in posts}
    targets = [target for post in posts for target in ctx.targets.for_post(post.id)]
    by_state: dict[State, list[TargetRecord]] = {}
    for target in targets:
        by_state.setdefault(target.state, []).append(target)

    def picked(states: Iterable[State]) -> tuple[TargetRecord, ...]:
        return tuple(sorted((t for s in states for t in by_state.get(s, ())), key=lambda t: t.id))

    paused = by_state.get(State.PAUSED, [])
    signed_out = [t for t in paused if t.paused_until is None]  # an auth error: nothing resumes until they sign in
    return Agenda(
        as_of=ctx.clock.now(),
        new_videos=tuple(_new(videos, known_paths, sizes, hashes, fingerprint)),
        to_write=picked(WRITE),
        to_approve=picked(APPROVE),
        coming=picked(COMING),
        working=tuple(sorted([*picked(WORKING), *(t for t in paused if t.paused_until is not None)], key=_id)),
        needs_person=tuple(sorted([*picked(PERSON), *signed_out], key=_id)),
        ended=tuple(t for t in picked(ENDED) if since is None or _ended_after(ctx, t, since)),
    )


def _new(
    videos: Iterable[Path], known: set[Path], sizes: set[int], hashes: set[str], fingerprint: Callable[[Path], str]
) -> Iterable[Path]:
    for path in videos:
        if _same(path) in known:
            continue
        try:
            if path.stat().st_size in sizes and fingerprint(path) in hashes:
                continue  # the same video under another name or in another place
        except OSError:
            continue  # gone, or still being copied in: the next look sees it
        yield path


def _ended_after(ctx: Context, target: TargetRecord, since: datetime) -> bool:
    """Whether the target reached the state it is in after `since`: its last state change is that late."""
    changes = [e for e in ctx.events.for_target(target.id) if e.detail.get("to") == target.state.value]
    return bool(changes) and changes[-1].at > since


def _same(path: Path) -> Path:
    try:
        return path.expanduser().resolve()
    except OSError:
        return path


def _id(target: TargetRecord) -> int:
    return target.id
