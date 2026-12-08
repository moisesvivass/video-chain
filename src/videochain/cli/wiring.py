"""Build the chain from the settings: the one place that knows every concrete class."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from ..auth.secrets import SecretStore, open_store, secret_name
from ..config.settings import Settings
from ..domain.ports import Platform
from ..platforms.local import LocalPlatform
from ..recipe.brief import RecipeError, Writer
from ..recipe.manual import ManualWriter
from ..services.context import Context
from ..store.db import Database
from ..store.events import EventLog
from ..store.posts import PostRepo
from ..store.targets import TargetRepo

CLAUDE_KEY = secret_name("claude", "default", "api_key")


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


@dataclass(frozen=True)
class Deps:
    settings: Settings
    secrets: SecretStore
    clock: SystemClock


type AdapterFactory = Callable[[Deps], Platform]

ADAPTERS: dict[str, AdapterFactory] = {
    "local": lambda deps: LocalPlatform(deps.settings.export_dir, deps.clock.now),
}


def open_chain(settings: Settings) -> Context:
    db = Database(settings.db_path)
    deps = Deps(settings, open_store(settings.home), SystemClock())
    platforms = {name: ADAPTERS[name](deps) for name in settings.platforms if name in ADAPTERS}
    return Context(PostRepo(db), TargetRepo(db), EventLog(db), platforms, deps.clock)


def writer(settings: Settings) -> Writer:
    if settings.writer == "manual":
        return ManualWriter()
    key = open_store(settings.home).get(CLAUDE_KEY)
    if not key:
        raise RecipeError('no Anthropic key yet: run `videochain connect claude`, or set writer = "manual"')
    import anthropic  # only commands that draft with Claude pay for this import

    from ..recipe.claude import ClaudeWriter

    return ClaudeWriter(anthropic.Anthropic(api_key=key, max_retries=2))
