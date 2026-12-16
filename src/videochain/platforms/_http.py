"""The HTTP call every adapter makes: classified errors, retries only where retrying is safe. Also the small
helpers adapters share: reading an error body, a wait header, an id for a URL path, a video file."""

from __future__ import annotations

import mimetypes
import time
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import httpx

from ..domain.errors import ErrorKind, PlatformError, unmapped
from ..domain.models import Label

type Classifier = Callable[[httpx.Response, datetime], PlatformError | None]
"""A platform's error table, run on every response: a classified error, or None. On an error status, None
falls back to the HTTP status; on a success status, None means the response is a success."""

REASON_MAX = 300
BACKOFF_S = (1.0, 3.0, 9.0)
READ_BYTES = 1 << 20
VIDEO_TYPES = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}


class Unmapped(PlatformError):
    """What a classifier returns for a success status whose body is still a refusal its table has no row for.
    `Api` maps it as rule 5 says: uncertain once the call sent a body, invalid before."""

    def __init__(self, reason: str) -> None:
        super().__init__(ErrorKind.UNCERTAIN, reason)


def bearer(token: str) -> dict[str, str]:
    """The Authorization header. Tokens go in this header, never in a URL."""
    return {"Authorization": f"Bearer {token}"}


SECRET_PARAMS = frozenset({"access_token", "client_secret", "refresh_token", "fb_exchange_token", "key", "code"})


def credentials(request: httpx.Request) -> list[str]:
    """The credential values a request carries: its Authorization header and any secret query parameter."""
    authorization = request.headers.get("authorization", "")
    found = [authorization.partition(" ")[2] or authorization]
    found += [value for key, value in request.url.params.multi_items() if key in SECRET_PARAMS]
    return [value for value in found if len(value) >= 8]


def json_body(response: httpx.Response) -> dict[str, Any]:
    """The response body as a JSON object; {} when it is not one."""
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def retry_after(response: httpx.Response, now: datetime, header: str = "Retry-After") -> datetime | None:
    """When a wait header says to come back: seconds from now, or an HTTP date."""
    value = response.headers.get(header)
    if not value:
        return None
    if value.isdigit():
        return now + timedelta(seconds=int(value))
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return when if when.tzinfo else when.replace(tzinfo=UTC)  # "-0000" parses without a zone; HTTP dates are UTC


def reason_of(response: httpx.Response) -> str:
    """A short reason from the platform's error body: its message fields, never headers or the request."""
    body = json_body(response)
    error = body.get("error", body)
    if not error:
        return f"HTTP {response.status_code}"
    if isinstance(error, dict):
        parts = [str(error[k]) for k in ("code", "error_subcode", "message", "error_user_msg") if error.get(k)]
        text = ": ".join(parts) or str(error)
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


def named(name: object, handle: object) -> str:
    """An account as a person knows it: `Bread at home (@breadathome)`, or whichever of the two there is."""
    at = f"@{str(handle).lstrip('@')}" if handle else ""
    return f"{name} ({at})" if name and at else str(name or at)


def ai_label(options: Mapping[str, str], key: str) -> str:
    """What the review says about the platform's AI label, which is off unless the option turns it on."""
    return Label("Has the AI-made label") if options.get(key) == "true" else "No AI-made label"


def cover(options: Mapping[str, str], key: str) -> tuple[str, ...]:
    """The moment of the video picked as its cover, in milliseconds, when one was picked."""
    at = options.get(key, "")
    return (f"Cover: the video at {int(at) / 1000:g} seconds",) if at.isdigit() else ()


def numeric_id(value: str, what: str) -> str:
    """An id that goes into a URL path: digits only, so it can never change the path."""
    if not value.isdigit():
        raise PlatformError(ErrorKind.INVALID, f"not a {what} id: {value!r}")
    return value


def video_content_type(path: Path) -> str:
    """The Content-Type of a video file, from its extension."""
    suffix = path.suffix.lower()
    if suffix in VIDEO_TYPES:
        return VIDEO_TYPES[suffix]
    guessed = mimetypes.guess_type(path.name)[0]
    return guessed if guessed and guessed.startswith("video/") else "application/octet-stream"


def read_range(path: Path, offset: int, size: int) -> bytes:
    """`size` bytes of a file from `offset` (fewer at its end). Only that part is read."""
    with path.open("rb") as file:
        file.seek(offset)
        return file.read(size)


class FileFrom:
    """A file from `offset` to its end, read in chunks as httpx sends it."""

    def __init__(self, path: Path, offset: int) -> None:
        self.path, self.offset = path, offset

    def __iter__(self) -> Iterator[bytes]:
        with self.path.open("rb") as file:
            file.seek(self.offset)
            while chunk := file.read(READ_BYTES):
                yield chunk


class Api:
    """Sends requests for one adapter.

    `idempotent=True` marks calls that are safe to repeat (reads, status polls, a chunk at a known offset):
    only those are retried, unless `retry=False` asks to raise a transient error at once. A call that is not
    idempotent and fails after its body may have been sent raises UNCERTAIN, so the chain reconciles instead
    of retrying."""

    def __init__(
        self,
        http: httpx.Client,
        classify: Classifier,
        now: Callable[[], datetime],
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.http, self.classify, self.now, self.sleep = http, classify, now, sleep

    def call(self, method: str, url: str, *, idempotent: bool, retry: bool = True, **kwargs: Any) -> httpx.Response:
        host = httpx.URL(url).host
        for delay in (*BACKOFF_S, None):
            try:
                response = self.http.request(method, url, **kwargs)
            except (
                httpx.ConnectError,
                httpx.ConnectTimeout,
            ) as exc:  # nothing arrived: safe to try again
                error, safe = PlatformError(ErrorKind.TRANSIENT, f"cannot reach {host}: {type(exc).__name__}"), True
            except httpx.TransportError as exc:  # the request may have arrived
                kind = ErrorKind.TRANSIENT if idempotent else ErrorKind.UNCERTAIN
                error, safe = PlatformError(kind, f"{type(exc).__name__} talking to {host}"), idempotent
            else:
                classified = self.classify(response, self.now())
                if classified is None and response.status_code < 400:
                    return response
                if isinstance(classified, Unmapped):
                    classified = unmapped(classified.reason, body_sent=not idempotent)
                error = classified or by_status(response, idempotent=idempotent, now=self.now())
                error.scrub(credentials(response.request))
                safe = idempotent
            if delay is None or not (safe and retry) or error.kind is not ErrorKind.TRANSIENT:
                raise error
            self.sleep(delay)
        raise AssertionError("unreachable")

    def json(self, method: str, url: str, *, idempotent: bool, **kwargs: Any) -> dict[str, Any]:
        data: dict[str, Any] = self.call(method, url, idempotent=idempotent, **kwargs).json()
        return data
