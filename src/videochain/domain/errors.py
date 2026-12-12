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


PARTIAL_MIN = 4  # a shorter tail could be ordinary text


class PlatformError(Exception):
    """An error raised by an adapter, already classified. `reason` is the platform's own words, for an agent and
    the history; `advice`, when the adapter knows the cause, is one plain sentence for the person with the one
    thing to do next, and never quotes the platform (no codes, no web addresses)."""

    def __init__(self, kind: ErrorKind, reason: str, retry_after: datetime | None = None, *, advice: str = "") -> None:
        super().__init__(f"{kind.value}: {reason}")
        self.kind, self.reason, self.retry_after, self.advice = kind, reason, retry_after, advice

    def scrub(self, secrets: Iterable[str]) -> PlatformError:
        """Remove these values from the reason, in place: a platform may quote a credential back."""
        for secret in secrets:
            self.reason = self.reason.replace(secret, "[redacted]")
            # a reason cut to length may end in the first part of a credential
            for size in range(min(len(secret), len(self.reason)) - 1, PARTIAL_MIN - 1, -1):
                if self.reason.endswith(secret[:size]):
                    self.reason = self.reason[:-size] + "[redacted]"
                    break
        self.args = (f"{self.kind.value}: {self.reason}",)
        return self


def unmapped(reason: str, *, body_sent: bool) -> PlatformError:
    """An error no table maps: uncertain once any request body was sent, invalid before."""
    return PlatformError(ErrorKind.UNCERTAIN if body_sent else ErrorKind.INVALID, reason)
