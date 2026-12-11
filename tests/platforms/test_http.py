from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from tests.factories import NOW
from videochain.domain.errors import ErrorKind, PlatformError
from videochain.platforms._http import Api, FileFrom, Unmapped, numeric_id, read_range, reason_of, video_content_type

URL = "https://api.example.com/v1/thing"


def api(handler: Callable[[httpx.Request], httpx.Response], classify=lambda r, now: None) -> tuple[Api, list[float]]:
    slept: list[float] = []
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Api(client, classify, now=lambda: NOW, sleep=slept.append), slept


def flaky(*responses: httpx.Response | Exception) -> tuple[Callable[[httpx.Request], httpx.Response], list[int]]:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        item = responses[min(len(calls), len(responses)) - 1]
        if isinstance(item, Exception):
            raise item
        return item

    return handler, calls


def test_idempotent_call_retries_transient_errors_then_succeeds() -> None:
    handler, calls = flaky(httpx.Response(503), httpx.Response(502), httpx.Response(200, json={"ok": True}))
    client, slept = api(handler)
    assert client.json("GET", URL, idempotent=True) == {"ok": True}
    assert len(calls) == 3 and slept == [1.0, 3.0]


def test_idempotent_call_gives_up_after_the_last_backoff() -> None:
    handler, calls = flaky(httpx.Response(500))
    client, _ = api(handler)
    with pytest.raises(PlatformError) as err:
        client.call("GET", URL, idempotent=True)
    assert err.value.kind is ErrorKind.TRANSIENT and len(calls) == 4


def test_a_server_error_after_sending_a_body_is_uncertain_and_never_retried() -> None:
    handler, calls = flaky(httpx.Response(500))
    client, _ = api(handler)
    with pytest.raises(PlatformError) as err:
        client.call("POST", URL, idempotent=False, json={"title": "x"})
    assert err.value.kind is ErrorKind.UNCERTAIN and len(calls) == 1


def test_a_timeout_on_a_post_is_uncertain() -> None:
    handler, calls = flaky(httpx.ReadTimeout("slow"))
    client, _ = api(handler)
    with pytest.raises(PlatformError) as err:
        client.call("POST", URL, idempotent=False)
    assert err.value.kind is ErrorKind.UNCERTAIN and len(calls) == 1


def test_a_connect_error_is_retried_even_on_a_post_because_nothing_was_sent() -> None:
    handler, calls = flaky(httpx.ConnectError("down"), httpx.Response(201, json={"id": "9"}))
    client, _ = api(handler)
    assert client.json("POST", URL, idempotent=False) == {"id": "9"}
    assert len(calls) == 2


@pytest.mark.parametrize(
    ("status", "kind"),
    [(400, ErrorKind.INVALID), (401, ErrorKind.AUTH), (403, ErrorKind.INVALID), (429, ErrorKind.LIMIT)],
)
def test_status_fallback(status: int, kind: ErrorKind) -> None:
    handler, calls = flaky(httpx.Response(status))
    client, _ = api(handler)
    with pytest.raises(PlatformError) as err:
        client.call("GET", URL, idempotent=True)
    assert err.value.kind is kind and len(calls) == 1


def test_limit_reads_retry_after_seconds() -> None:
    handler, _ = flaky(httpx.Response(429, headers={"Retry-After": "120"}))
    client, _ = api(handler)
    with pytest.raises(PlatformError) as err:
        client.call("GET", URL, idempotent=True)
    assert err.value.retry_after == NOW + timedelta(seconds=120)


def test_the_platform_table_wins_over_the_status() -> None:
    def classify(response: httpx.Response, now: datetime) -> PlatformError | None:
        if response.json().get("error", {}).get("code") == 190:
            return PlatformError(ErrorKind.AUTH, "token expired")
        return None

    handler, _ = flaky(httpx.Response(400, json={"error": {"code": 190, "message": "Session has expired"}}))
    client, _ = api(handler, classify)
    with pytest.raises(PlatformError) as err:
        client.call("GET", URL, idempotent=True)
    assert err.value.kind is ErrorKind.AUTH


def test_reason_uses_the_error_body_and_never_the_request() -> None:
    request = httpx.Request("POST", URL, headers={"Authorization": "Bearer SENTINEL-SECRET"})
    response = httpx.Response(400, json={"error": {"code": 100, "message": "Invalid parameter"}}, request=request)
    reason = reason_of(response)
    assert reason == "HTTP 400: 100: Invalid parameter"
    assert "SENTINEL" not in reason


def test_reason_of_a_body_that_is_not_json() -> None:
    assert reason_of(httpx.Response(502, text="<html>bad gateway</html>")) == "HTTP 502"


def test_credentials_the_request_carried_are_scrubbed_from_the_reason() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": f"bad token {request.headers['authorization']}"}})

    client, _ = api(handler)
    with pytest.raises(PlatformError) as err:
        client.call(
            "GET",
            URL + "?access_token=SENTINEL-QUERY",
            idempotent=True,
            headers={"Authorization": "Bearer SENTINEL-HEADER"},
        )
    assert "SENTINEL" not in err.value.reason and "SENTINEL" not in str(err.value)
    assert "[redacted]" in err.value.reason


def test_a_success_status_the_table_calls_an_error_raises_scrubbed_and_by_the_same_retry_rules() -> None:
    def classify(response: httpx.Response, now: datetime) -> PlatformError | None:
        kind, header = response.json().get("error"), response.request.headers.get("authorization")
        return PlatformError(ErrorKind(kind), f"refused {header}") if kind else None

    handler, calls = flaky(httpx.Response(200, json={"error": "transient"}), httpx.Response(200, json={"ok": 1}))
    client, slept = api(handler, classify)
    assert client.json("GET", URL, idempotent=True) == {"ok": 1}
    assert len(calls) == 2 and slept == [1.0]

    handler, calls = flaky(httpx.Response(200, json={"error": "limit"}))
    client, _ = api(handler, classify)
    with pytest.raises(PlatformError) as err:
        client.call("GET", URL, idempotent=True, headers={"Authorization": "Bearer SENTINEL-HEADER"})
    assert err.value.kind is ErrorKind.LIMIT and "SENTINEL" not in err.value.reason and len(calls) == 1


@pytest.mark.parametrize(("idempotent", "kind"), [(True, ErrorKind.INVALID), (False, ErrorKind.UNCERTAIN)])
def test_an_unmapped_refusal_is_uncertain_only_once_a_body_was_sent(idempotent: bool, kind: ErrorKind) -> None:
    handler, calls = flaky(httpx.Response(200, json={"error": "new"}))
    client, _ = api(handler, lambda r, now: Unmapped("HTTP 200: new"))
    with pytest.raises(PlatformError) as err:
        client.call("POST", URL, idempotent=idempotent)
    assert err.value.kind is kind and len(calls) == 1


def test_retry_false_raises_a_transient_error_at_once() -> None:
    handler, calls = flaky(httpx.Response(503), httpx.Response(200))
    client, slept = api(handler)
    with pytest.raises(PlatformError) as err:
        client.call("PUT", URL, idempotent=True, retry=False)
    assert err.value.kind is ErrorKind.TRANSIENT and len(calls) == 1 and slept == []


def test_numeric_id() -> None:
    assert numeric_id("123", "Pin") == "123"
    with pytest.raises(PlatformError) as err:
        numeric_id("../boards", "Pin")
    assert err.value.kind is ErrorKind.INVALID


def test_video_content_type() -> None:
    assert video_content_type(Path("a.MP4")) == "video/mp4"
    assert video_content_type(Path("a.mov")) == "video/quicktime"
    assert video_content_type(Path("a.webm")) == "video/webm"
    assert video_content_type(Path("a.bin")) == "application/octet-stream"


def test_file_readers(tmp_path: Path) -> None:
    path = tmp_path / "v.mp4"
    path.write_bytes(bytes(range(256)) * 5000)
    assert read_range(path, 10, 5) == bytes(range(10, 15))
    assert read_range(path, len(path.read_bytes()) - 2, 10) == bytes([254, 255])
    assert b"".join(FileFrom(path, 7)) == path.read_bytes()[7:]


def test_a_retry_after_date_without_a_zone_is_read_as_utc() -> None:
    handler, _ = flaky(httpx.Response(429, headers={"Retry-After": "Wed, 09 Dec 2026 10:00:00 -0000"}))
    client, _ = api(handler)
    with pytest.raises(PlatformError) as err:
        client.call("GET", URL, idempotent=True)
    assert err.value.retry_after == datetime(2026, 12, 9, 10, tzinfo=UTC)


def test_a_connect_timeout_is_retried_like_a_connect_error() -> None:
    handler, calls = flaky(httpx.ConnectTimeout("slow"), httpx.Response(200, json={}))
    client, _ = api(handler)
    client.call("POST", "https://api.example.com/x", idempotent=False)
    assert len(calls) == 2
