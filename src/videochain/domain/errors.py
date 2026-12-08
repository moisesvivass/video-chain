"""The five error kinds. Every platform error is mapped to exactly one, and each kind has one handling."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from enum import StrEnum


class ErrorKind(StrEnum):
    TRANSIENT = "transient"  # retry with backoff, only on idempotent calls
    LIMIT = "limit"  # quota or rate limit: pause until the reset
    AUTH = "auth"  # the token is gone or revoked: pause, ask the person to reconnect
    INVALID = "invalid"  # the request is wrong: fail with the reason
    UNCERTAIN = "uncertain"  # something may have been posted: reconcile, then a person


class PlatformError(Exception):
    """An error raised by an adapter, already classified."""

    def __init__(self, kind: ErrorKind, reason: str, retry_after: datetime | None = None) -> None:
        super().__init__(f"{kind.value}: {reason}")
        self.kind, self.reason, self.retry_after = kind, reason, retry_after

    def scrub(self, secrets: Iterable[str]) -> PlatformError:
        """Remove these values from the reason, in place: a platform may quote a credential back."""
        for secret in secrets:
            self.reason = self.reason.replace(secret, "[redacted]")
        self.args = (f"{self.kind.value}: {self.reason}",)
        return self


def unmapped(reason: str, *, body_sent: bool) -> PlatformError:
    """An error no table maps: uncertain once any request body was sent, invalid before."""
    return PlatformError(ErrorKind.UNCERTAIN if body_sent else ErrorKind.INVALID, reason)
