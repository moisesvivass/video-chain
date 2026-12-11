"""Build the chain from the settings: the one place that knows every concrete class."""

from __future__ import annotations

import functools
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

import httpx

from ..auth import oauth
from ..auth.secrets import SecretStore, open_store, secret_name
from ..auth.tokens import Refresher, StoredTokens, TokenSet
from ..config.settings import Settings
from ..domain.errors import ErrorKind, PlatformError
from ..domain.ports import Platform
from ..platforms.local import LocalPlatform
from ..platforms.registry import KITS, Kit
from ..recipe.brief import RecipeError, Writer
from ..recipe.manual import ManualWriter
from ..services.connect import Connected, connect
from ..services.context import Context
from ..store.db import Database
from ..store.events import EventLog
from ..store.lock import Busy, wait_lock
from ..store.posts import PostRepo
from ..store.targets import TargetRepo
from .form import client_id_for

CLAUDE_KEY = secret_name("claude", "default", "api_key")
TIMEOUT = httpx.Timeout(30.0, read=300.0)  # a large chunk can take minutes on a slow connection


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


def app_secret_name(kit: Kit) -> str:
    """One client secret per developer app, shared by the platforms that use the same app."""
    return secret_name(kit.app, "app", "client_secret")


def http_client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT, follow_redirects=False, headers={"User-Agent": "video-chain"})


def sign_in(
    settings: Settings,
    name: str,
    *,
    client_id: str,
    account: str,
    new_secret: Callable[[], str],
    fresh: bool = False,
) -> list[Connected]:
    """Connect a platform account through the browser. The app's client secret comes from the keyring; when
    there is none, or `fresh` asks for another, `new_secret` gives one, and it is kept in the keyring once the
    platform accepts it."""
    kit = KITS[name]
    store = open_store(settings.home)
    secret = None if fresh else store.get(app_secret_name(kit))
    keep = None
    if secret is None:
        secret = new_secret()
        keep = functools.partial(store.set, app_secret_name(kit))
    clock = SystemClock()
    with http_client() as http:
        return connect(
            name,
            kit,
            client_id=client_id,
            client_secret=secret,
            account=account,
            tokens=StoredTokens(store, clock, {}),
            http=http,
            now=clock.now,
            keep_secret=keep,
        )


def _refresher(kit: Kit, client_id: str, store: SecretStore, http: httpx.Client, clock: SystemClock) -> Refresher:
    def refresh(tokens: TokenSet) -> TokenSet:
        return oauth.refresh(kit.oauth, client_id, store.get(app_secret_name(kit)), http, tokens, clock.now())

    return refresh


@contextmanager
def _refresh_lock(settings: Settings) -> Iterator[None]:
    """Another videochain process is renewing a token: wait, and if it takes too long, try again later
    (nothing was sent), instead of leaving the post unsure."""
    try:
        with wait_lock(settings.refresh_lock_path):
            yield
    except Busy as err:
        raise PlatformError(ErrorKind.TRANSIENT, str(err)) from None


def open_chain(settings: Settings) -> Context:
    """The chain for one command: the process ends with it, and so do its connections."""
    return _build(settings, Database(settings.db_path), http_client())


@contextmanager
def chain_for(settings: Settings) -> Iterator[Context]:
    """The chain for one call in a process that keeps running (the MCP server), closed after the call."""
    db, http = Database(settings.db_path), http_client()
    try:
        yield _build(settings, db, http)
    finally:
        http.close()
        db.close()


def _build(settings: Settings, db: Database, http: httpx.Client) -> Context:
    clock, store = SystemClock(), open_store(settings.home)
    # Tokens are renewed with the client ID the sign-in used: the extension form's when it has one.
    refreshers = {
        name: _refresher(KITS[name], client_id_for(settings, name, os.environ), store, http, clock)
        for name in settings.platforms
        if name in KITS
    }
    tokens = StoredTokens(store, clock, refreshers, guard=lambda: _refresh_lock(settings))
    platforms: dict[str, Platform] = {}
    for name, p in settings.platforms.items():
        if name == "local":
            platforms[name] = LocalPlatform(settings.export_dir, clock.now)
        elif name in KITS:
            platforms[name] = KITS[name].build(http, tokens, p.account, clock.now)
    accounts = {name: p.account for name, p in settings.platforms.items()}
    return Context(PostRepo(db), TargetRepo(db), EventLog(db), platforms, clock, accounts)


def writer(settings: Settings) -> Writer:
    if settings.writer == "manual":
        return ManualWriter()
    key = open_store(settings.home).get(CLAUDE_KEY)
    if not key:
        raise RecipeError('no Anthropic key yet: connect claude first, or set writer = "manual" in your settings')
    import anthropic  # only commands that draft with Claude pay for this import

    from ..recipe.claude import ClaudeWriter

    return ClaudeWriter(anthropic.Anthropic(api_key=key, max_retries=2))
