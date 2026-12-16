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
from ..store.records import EventRecord, TargetRecord
from .context import Context

WRITE = (State.NEW,)
APPROVE = (State.DRAFTED,)
COMING = (State.APPROVED, State.QUEUED)
WORKING = (State.PUBLISHING, State.PROCESSING)
PERSON = (State.UNCERTAIN, State.MISMATCH)
ENDED = (State.PUBLISHED, State.VERIFIED, State.FAILED)
# One ending can pass through several of these (published, then verified, maybe mismatch and accepted): it ended
# when the last run of them began, so a routine hears about it once.
AFTER_END = frozenset(s.value for s in (*ENDED, State.MISMATCH))


@dataclass(frozen=True)
class Agenda:
    """Targets by what they wait for. A target is in one list only."""

    as_of: datetime
    cursor: int  # the last event this look covers: pass it back as `since` to hear only later endings
    new_videos: tuple[Path, ...]  # in the videos folder and never added
    to_write: tuple[TargetRecord, ...]  # added, no text yet
    to_approve: tuple[TargetRecord, ...]  # text written: only the person's yes is missing
    coming: tuple[TargetRecord, ...]  # approved, waiting for their time or for the next send
    working: tuple[TargetRecord, ...]  # uploading or being processed by the network
    needs_person: tuple[TargetRecord, ...]  # only the person can settle these (and a sign-in that ran out)
    ended: tuple[TargetRecord, ...]  # ended after event `since` (all when no `since`), up to `cursor`, newest first

    @property
    def empty(self) -> bool:
        return not any(
            (self.new_videos, self.to_write, self.to_approve, self.coming, self.working, self.needs_person, self.ended)
        )


def agenda(
    ctx: Context,
    videos: Iterable[Path],
    fingerprint: Callable[[Path], str],
    since: int | None = None,
) -> Agenda:
    """Everything the chain knows, sorted by what it waits for. `videos` are the files in the videos folder;
    `fingerprint` (the file's sha256) is only called for a file whose size matches a video already added, so a
    renamed or moved copy is not offered again and a folder of large files is not read through on every look. A
    file at the path of a video already added is new again only if its size changed (a new export over it)."""
    # Events are numbered in the order they are written, so the cursor is read first: an ending written while
    # this runs is past it, left out now and reported next time. A clock could not promise that.
    cursor = ctx.events.last_id()
    as_of = ctx.clock.now()
    posts = ctx.posts.all()
    known_paths = {_same(post.source_path): post.media.size_bytes for post in reversed(posts)}  # newest wins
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
    endings = {t.id: end for t in picked(ENDED) if (end := _ending(ctx, t)) is not None and end.id <= cursor}
    ended = [t for t in picked(ENDED) if t.id in endings and (since is None or endings[t.id].id > since)]
    return Agenda(
        as_of=as_of,
        cursor=cursor,
        new_videos=tuple(_new(videos, known_paths, sizes, hashes, fingerprint)),
        to_write=picked(WRITE),
        to_approve=picked(APPROVE),
        coming=picked(COMING),
        working=tuple(sorted([*picked(WORKING), *(t for t in paused if t.paused_until is not None)], key=_id)),
        needs_person=tuple(sorted([*picked(PERSON), *signed_out], key=_id)),
        ended=tuple(sorted(ended, key=lambda t: (endings[t.id].at, t.id), reverse=True)),
    )


def _new(
    videos: Iterable[Path],
    known: dict[Path, int],
    sizes: set[int],
    hashes: set[str],
    fingerprint: Callable[[Path], str],
) -> Iterable[Path]:
    for path in videos:
        try:
            size = path.stat().st_size
            if known.get(_same(path)) == size:
                continue  # the file that was added, still there
            if size in sizes and fingerprint(path) in hashes:
                continue  # the same video under another name or in another place
        except OSError:
            continue  # gone, or still being copied in: the next look sees it
        yield path


def _ending(ctx: Context, target: TargetRecord) -> EventRecord | None:
    """When the target's latest ending began: the first of the state changes, counted back from the last one,
    that all lead to an ended state. A retry after a failure starts a new ending; a verify after a publish
    does not."""
    began = None
    for event in reversed([e for e in ctx.events.for_target(target.id) if "to" in e.detail]):
        if event.detail["to"] not in AFTER_END:
            break
        began = event
    return began


def _same(path: Path) -> Path:
    try:
        return path.expanduser().resolve()
    except OSError:
        return path


def _id(target: TargetRecord) -> int:
    return target.id
