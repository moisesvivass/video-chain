"""Rule 6 of docs/architecture.md: a planted secret appears in no database row and no output, whatever fails.

A real adapter (YouTube) talks to a mocked platform that misbehaves in every way it can, and puts the token
it received into each of its error answers. The token must still never be written or printed."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

from tests.factories import media
from tests.fakes import FixedClock, MemoryStore
from videochain.auth.tokens import StoredTokens, TokenSet
from videochain.cli.commands.run import tick_cmd
from videochain.domain.models import Sound, Visibility
from videochain.media.probe import sha256_file
from videochain.platforms.youtube import YouTubePlatform
from videochain.services.approve import approve
from videochain.services.context import Context
from videochain.services.publish import publish
from videochain.store.db import Database
from videochain.store.events import EventLog
from videochain.store.posts import PostRepo
from videochain.store.targets import TargetRepo

SENTINEL = "SENTINEL-TOKEN-7f3a"


def echo(status: int) -> Callable[[httpx.Request], httpx.Response]:
    """A platform answer that quotes the request's own Authorization header back."""

    def reply(request: httpx.Request) -> httpx.Response:
        header = request.headers.get("authorization", "")
        body = {"error": {"code": status, "message": f"bad {header}", "errors": [{"reason": header}]}}
        return httpx.Response(status, json=body, headers={"X-Debug": header})

    return reply


def crash(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout(f"timed out with {request.headers.get('authorization')}")


ANSWERS = [echo(400), echo(401), echo(403), echo(429), echo(500), echo(503), crash]


@pytest.mark.parametrize("answer", ANSWERS)
def test_the_token_is_never_stored_or_printed(
    answer: Callable[[httpx.Request], httpx.Response],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock, store = FixedClock(), MemoryStore()
    tokens = StoredTokens(store, clock, {})
    tokens.save("youtube", "me", TokenSet(SENTINEL, expires_at=clock.now() + timedelta(hours=1)))
    http = httpx.Client(transport=httpx.MockTransport(answer))
    youtube = YouTubePlatform(http, tokens, "me", clock.now, sleep=lambda s: None)
    db = Database(tmp_path / "chain.db")
    ctx = Context(PostRepo(db), TargetRepo(db), EventLog(db), {"youtube": youtube}, clock)

    video = tmp_path / "v.mp4"
    video.write_bytes(b"video")
    post = ctx.posts.add(video, sha256_file(video), media(), "notes", clock.now())
    target = ctx.targets.create(post.id, "youtube", "me", Visibility.PRIVATE, Sound.KEEP, clock.now())
    ctx.targets.write_draft(target.id, text="text", title="title", tags=(), author="person", now=clock.now())
    approve(ctx, target.id)
    publish(ctx, target.id)

    monkeypatch.setattr("videochain.cli.commands.run.chain_of", lambda args: (_Settings(tmp_path), ctx))
    clock.advance(timedelta(hours=2))
    tick_cmd(None)  # type: ignore[arg-type]

    dump = "\n".join(str(tuple(row)) for table in TABLES for row in db.conn.execute(f"SELECT * FROM {table}"))  # noqa: S608
    out = capsys.readouterr()
    assert SENTINEL not in dump
    assert SENTINEL not in out.out and SENTINEL not in out.err


TABLES = ("posts", "targets", "drafts", "approvals", "intents", "events")


class _Settings:
    """The one field `tick_cmd` reads from the settings."""

    def __init__(self, home: Path) -> None:
        self.lock_path = home / "run.lock"
