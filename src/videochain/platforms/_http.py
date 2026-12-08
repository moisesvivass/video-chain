"""The HTTP call every adapter makes: classified errors, retries only where retrying is safe."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from ..domain.errors import ErrorKind, PlatformError

type Classifier = Callable[[httpx.Response], PlatformError | None]
"""A platform's error table: a classified error, or None to fall back to the HTTP status."""

REASON_MAX = 300
BACKOFF_S = (1.0, 3.0, 9.0)


def retry_after(response: httpx.Response, now: datetime) -> datetime | None:
    value = response.headers.get("Retry-After")
    if not value:
        return None
    if value.isdigit():
        return now + timedelta(seconds=int(value))
    try:
        return parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None


def reason_of(response: httpx.Response) -> str:
    """A short reason from the platform's error body: its message fields, never headers or the request."""
    try:
        body: Any = response.json()
    except ValueError:
        return f"HTTP {response.status_code}"
    error = body.get("error", body) if isinstance(body, dict) else body
    if isinstance(error, dict):
        parts = [str(error[k]) for k in ("code", "error_subcode", "message", "error_user_msg") if error.get(k)]
        text = ": ".join(parts) or str(error)[:REASON_MAX]
    else:
        text = str(error)
    return f"HTTP {response.status_code}: {text}"[:REASON_MAX]


def by_status(response: httpx.Response, *, idempotent: bool, now: datetime) -> PlatformError:
    """The fallback mapping when a platform's own table has no row for this error."""
    status, reason = response.status_code, reason_of(response)
    if status == 429:
        return PlatformError(ErrorKind.LIMIT, reason, retry_after(response, now))
    if status == 401:
        return PlatformError(ErrorKind.AUTH, reason)
    if status >= 500:
        return PlatformError(ErrorKind.TRANSIENT if idempotent else ErrorKind.UNCERTAIN, reason)
    return PlatformError(ErrorKind.INVALID, reason)


class Api:
    """Sends requests for one adapter.

    `idempotent=True` marks calls that are safe to repeat (reads, status polls, a chunk at a known offset):
    only those are retried. A call that is not idempotent and fails after its body may have been sent
    raises UNCERTAIN, so the chain reconciles instead of retrying."""

    def __init__(
        self,
        http: httpx.Client,
        classify: Classifier,
        now: Callable[[], datetime],
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.http, self.classify, self.now, self.sleep = http, classify, now, sleep

    def call(self, method: str, url: str, *, idempotent: bool, **kwargs: Any) -> httpx.Response:
        host = httpx.URL(url).host
        for delay in (*BACKOFF_S, None):
            try:
                response = self.http.request(method, url, **kwargs)
            except httpx.ConnectError as exc:  # nothing reached the platform: always safe to try again
                error, safe = PlatformError(ErrorKind.TRANSIENT, f"cannot reach {host}: {type(exc).__name__}"), True
            except httpx.TransportError as exc:  # the request may have arrived
                kind = ErrorKind.TRANSIENT if idempotent else ErrorKind.UNCERTAIN
                error, safe = PlatformError(kind, f"{type(exc).__name__} talking to {host}"), idempotent
            else:
                if response.status_code < 400:
                    return response
                error = self.classify(response) or by_status(response, idempotent=idempotent, now=self.now())
                safe = idempotent
            if delay is None or not safe or error.kind is not ErrorKind.TRANSIENT:
                raise error
            self.sleep(delay)
        raise AssertionError("unreachable")

    def json(self, method: str, url: str, *, idempotent: bool, **kwargs: Any) -> dict[str, Any]:
        data: dict[str, Any] = self.call(method, url, idempotent=idempotent, **kwargs).json()
        return data
