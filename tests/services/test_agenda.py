from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from tests.factories import media
from tests.fakes import FixedClock
from videochain.domain.models import Sound, Visibility
from videochain.domain.states import Event
from videochain.services.agenda import agenda
from videochain.services.context import Context
from videochain.store.db import Database
from videochain.store.events import EventLog
from videochain.store.posts import PostRepo
from videochain.store.targets import Outcome, TargetRepo

SIZE = 1234


def chain(tmp_path: Path, clock: FixedClock) -> Context:
    db = Database(tmp_path / "chain.db")
    return Context(PostRepo(db), TargetRepo(db), EventLog(db), {}, clock)


def video(folder: Path, name: str, size: int = SIZE) -> Path:
    folder.mkdir(exist_ok=True)
    path = folder / name
    path.write_bytes(b"v" * size)
    return path


def target(ctx: Context, post_id: int, platform: str = "youtube", text: str = "") -> int:
    record = ctx.targets.create(post_id, platform, "acct", Visibility.PRIVATE, Sound.KEEP, ctx.clock.now())
    if text:
        ctx.targets.write_draft(record.id, text=text, title="", tags=(), author="agent", now=ctx.clock.now())
    return record.id


def move(ctx: Context, target_id: int, *events: Event, outcome: Outcome | None = None) -> None:
    for event in events:
        digest = "d" * 64 if event is Event.START else None
        ctx.targets.apply(target_id, event, ctx.clock.now(), digest=digest, outcome=outcome)


def never(_: Path) -> str:
    raise AssertionError("no file needed hashing")


def test_sorts_every_target_by_what_it_waits_for(tmp_path: Path) -> None:
    clock = FixedClock()
    ctx = chain(tmp_path, clock)
    folder = tmp_path / "videos"
    added = video(folder, "added.mp4")
    fresh = video(folder, "fresh.mp4", size=99)
    post = ctx.posts.add(added, "a" * 64, media(size_bytes=SIZE), "", clock.now())
    unwritten = target(ctx, post.id, "instagram")
    ready = target(ctx, post.id, "youtube", text="Bread")
    coming = target(ctx, post.id, "tiktok", text="Bread")
    move(ctx, coming, Event.APPROVE)
    signed_out = target(ctx, post.id, "facebook", text="Bread")
    move(ctx, signed_out, Event.APPROVE, Event.START, Event.PAUSE)  # an auth pause has no end time
    waiting = target(ctx, post.id, "pinterest", text="Bread")
    later = clock.now() + timedelta(hours=1)
    move(ctx, waiting, Event.APPROVE, Event.START, Event.PAUSE, outcome=Outcome(paused_until=later))
    live = target(ctx, post.id, "local", text="Bread")
    move(ctx, live, Event.APPROVE, Event.START, Event.PUBLISHED, outcome=Outcome(remote_id="1", remote_url="u"))

    found = agenda(ctx, [added, fresh], never)

    assert found.new_videos == (fresh,)
    assert [t.id for t in found.to_write] == [unwritten]
    assert [t.id for t in found.to_approve] == [ready]
    assert [t.id for t in found.coming] == [coming]
    assert [t.id for t in found.working] == [waiting]
    assert [t.id for t in found.needs_person] == [signed_out]
    assert [t.id for t in found.ended] == [live]
    assert found.as_of == clock.now()


def test_a_renamed_copy_of_an_added_video_is_not_new_and_only_same_size_files_are_hashed(tmp_path: Path) -> None:
    clock = FixedClock()
    ctx = chain(tmp_path, clock)
    folder = tmp_path / "videos"
    original = video(folder, "bread.mp4")
    ctx.posts.add(original, "a" * 64, media(size_bytes=SIZE), "", clock.now())
    copy = video(folder, "bread (final).mp4")
    other_same_size = video(folder, "cake.mp4")
    other_size = video(folder, "soup.mp4", size=7)
    hashed: list[str] = []

    def fingerprint(path: Path) -> str:
        hashed.append(path.name)
        return "a" * 64 if path == copy else "b" * 64

    found = agenda(ctx, [original, copy, other_same_size, other_size], fingerprint)

    assert found.new_videos == (other_same_size, other_size)
    assert sorted(hashed) == ["bread (final).mp4", "cake.mp4"]  # never the added file itself, nor another size


def test_since_reports_each_ending_once(tmp_path: Path) -> None:
    clock = FixedClock()
    ctx = chain(tmp_path, clock)
    post = ctx.posts.add(video(tmp_path / "videos", "a.mp4"), "a" * 64, media(), "", clock.now())
    first = target(ctx, post.id, "youtube", text="One")
    move(ctx, first, Event.APPROVE, Event.START, Event.PUBLISHED, outcome=Outcome(remote_id="1"))
    looked = ctx.events.last_id()
    clock.advance(timedelta(minutes=5))
    second = target(ctx, post.id, "tiktok", text="Two")
    move(ctx, second, Event.APPROVE, Event.START, Event.FAIL, outcome=Outcome(error="too long"))

    assert [t.id for t in agenda(ctx, [], never).ended] == [second, first]  # newest first
    assert [t.id for t in agenda(ctx, [], never, since=looked).ended] == [second]
    assert agenda(ctx, [], never, since=ctx.events.last_id()).empty


def test_a_file_that_vanishes_while_looking_is_skipped(tmp_path: Path) -> None:
    clock = FixedClock()
    ctx = chain(tmp_path, clock)
    ctx.posts.add(video(tmp_path / "videos", "a.mp4"), "a" * 64, media(size_bytes=SIZE), "", clock.now())
    gone = tmp_path / "videos" / "gone.mp4"

    assert agenda(ctx, [gone], never).new_videos == ()
    assert agenda(ctx, [], never).to_write == ()


def test_a_post_verified_after_it_was_reported_is_not_reported_again(tmp_path: Path) -> None:
    clock = FixedClock()
    ctx = chain(tmp_path, clock)
    post = ctx.posts.add(video(tmp_path / "videos", "a.mp4"), "a" * 64, media(), "", clock.now())
    live = target(ctx, post.id, "youtube", text="One")
    move(ctx, live, Event.APPROVE, Event.START, Event.PUBLISHED, outcome=Outcome(remote_id="1"))
    clock.advance(timedelta(seconds=1))
    reported = agenda(ctx, [], never)
    assert [t.id for t in reported.ended] == [live]
    clock.advance(timedelta(minutes=2))
    move(ctx, live, Event.VERIFIED)

    assert agenda(ctx, [], never, since=reported.cursor).ended == ()


def test_a_retried_post_that_ends_again_is_reported_again_and_the_newest_ending_comes_first(tmp_path: Path) -> None:
    clock = FixedClock()
    ctx = chain(tmp_path, clock)
    post = ctx.posts.add(video(tmp_path / "videos", "a.mp4"), "a" * 64, media(), "", clock.now())
    retried = target(ctx, post.id, "youtube", text="One")
    move(ctx, retried, Event.APPROVE, Event.START, Event.FAIL, outcome=Outcome(error="too long"))
    clock.advance(timedelta(minutes=1))
    other = target(ctx, post.id, "tiktok", text="Two")
    move(ctx, other, Event.APPROVE, Event.START, Event.PUBLISHED, outcome=Outcome(remote_id="2"))
    looked = ctx.events.last_id()
    clock.advance(timedelta(minutes=1))
    ctx.targets.write_draft(retried, text="Shorter", title="", tags=(), author="agent", now=clock.now())
    move(ctx, retried, Event.APPROVE, Event.START, Event.PUBLISHED, outcome=Outcome(remote_id="1"))

    assert [t.id for t in agenda(ctx, [], never).ended] == [retried, other]
    assert [t.id for t in agenda(ctx, [], never, since=looked).ended] == [retried]


def test_a_new_export_over_an_added_file_is_new_again(tmp_path: Path) -> None:
    clock = FixedClock()
    ctx = chain(tmp_path, clock)
    path = video(tmp_path / "videos", "bread.mp4")
    ctx.posts.add(path, "a" * 64, media(size_bytes=SIZE), "", clock.now())
    assert agenda(ctx, [path], never).new_videos == ()
    path.write_bytes(b"w" * (SIZE + 10))

    assert agenda(ctx, [path], lambda _: "c" * 64).new_videos == (path,)


def test_an_ending_written_after_the_look_began_is_kept_for_the_next_one(tmp_path: Path) -> None:
    """The cursor is the last event read, not a time: an ending written while a look runs is never lost."""
    clock = FixedClock()
    ctx = chain(tmp_path, clock)
    post = ctx.posts.add(video(tmp_path / "videos", "a.mp4"), "a" * 64, media(), "", clock.now())
    live = target(ctx, post.id, "youtube", text="One")
    move(ctx, live, Event.APPROVE, Event.START)
    real_last_id = ctx.events.last_id
    looked = real_last_id()

    def late_writer() -> int:  # the publish lands right after the look read its cursor
        move(ctx, live, Event.PUBLISHED, outcome=Outcome(remote_id="1"))
        return looked

    ctx.events.last_id = late_writer  # type: ignore[method-assign]
    first = agenda(ctx, [], never)
    ctx.events.last_id = real_last_id  # type: ignore[method-assign]
    assert first.ended == () and first.cursor == looked
    assert [t.id for t in agenda(ctx, [], never, since=first.cursor).ended] == [live]
