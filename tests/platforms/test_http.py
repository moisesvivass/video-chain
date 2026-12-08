from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta

import httpx
import pytest

from tests.factories import NOW
from videochain.domain.errors import ErrorKind, PlatformError
from videochain.platforms._http import Api, reason_of

URL = "https://api.example.com/v1/thing"


def api(handler: Callable[[httpx.Request], httpx.Response], classify=lambda r: None) -> tuple[Api, list[float]]:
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
    def classify(response: httpx.Response) -> PlatformError | None:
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
