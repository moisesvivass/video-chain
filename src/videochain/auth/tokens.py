"""OAuth tokens: stored as one secret per account, refreshed before they expire."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager, nullcontext
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta

from ..domain.errors import ErrorKind, PlatformError
from ..domain.ports import Clock
from .secrets import SecretStore, secret_name

REFRESH_MARGIN = timedelta(minutes=5)


@dataclass(frozen=True)
class TokenSet:
    access_token: str = field(repr=False)
    refresh_token: str | None = field(default=None, repr=False)
    expires_at: datetime | None = None
    extra: Mapping[str, str] = field(default_factory=dict, repr=False)

    def to_json(self) -> str:
        data = asdict(self)
        data["expires_at"] = self.expires_at.isoformat() if self.expires_at else None
        data["extra"] = dict(self.extra)
        return json.dumps(data)

    @classmethod
    def from_json(cls, raw: str) -> TokenSet:
        data = json.loads(raw)
        expires = data.get("expires_at")
        return cls(
            access_token=data["access_token"],
            refresh_token=data.get("refresh_token"),
            expires_at=datetime.fromisoformat(expires) if expires else None,
            extra=data.get("extra") or {},
        )

    def expired(self, now: datetime) -> bool:
        return self.expires_at is not None and self.expires_at - REFRESH_MARGIN <= now


type Refresher = Callable[[TokenSet], TokenSet]
"""Exchanges a refresh token for a new TokenSet (platforms that rotate refresh tokens return the new one)."""


class StoredTokens:
    """The chain's TokenProvider: reads tokens from the secret store and refreshes them when needed."""

    def __init__(
        self,
        store: SecretStore,
        clock: Clock,
        refreshers: Mapping[str, Refresher],
        guard: Callable[[], AbstractContextManager[object]] = nullcontext,
    ) -> None:
        """`guard` is held around a refresh: rotating refresh tokens break if two processes refresh at once."""
        self.store, self.clock, self.refreshers, self.guard = store, clock, refreshers, guard

    def load(self, platform: str, account_id: str) -> TokenSet | None:
        raw = self.store.get(secret_name(platform, account_id, "token"))
        return TokenSet.from_json(raw) if raw else None

    def save(self, platform: str, account_id: str, tokens: TokenSet) -> None:
        self.store.set(secret_name(platform, account_id, "token"), tokens.to_json())

    def forget(self, platform: str, account_id: str) -> None:
        self.store.delete(secret_name(platform, account_id, "token"))

    def access_token(self, platform: str, account_id: str) -> str:
        tokens = self._current(platform, account_id)
        if not tokens.expired(self.clock.now()):
            return tokens.access_token
        refresher = self.refreshers.get(platform)
        if tokens.refresh_token is None or refresher is None:
            raise PlatformError(ErrorKind.AUTH, f"the {platform} token expired: run `videochain connect {platform}`")
        with self.guard():
            tokens = self._current(platform, account_id)  # another process may have refreshed while we waited
            if not tokens.expired(self.clock.now()):
                return tokens.access_token
            fresh = refresher(tokens)
            self.save(platform, account_id, fresh)
        return fresh.access_token

    def _current(self, platform: str, account_id: str) -> TokenSet:
        tokens = self.load(platform, account_id)
        if tokens is None:
            raise PlatformError(ErrorKind.AUTH, f"{platform} is not connected: run `videochain connect {platform}`")
        return tokens
