from __future__ import annotations

import json
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

from tests.factories import NOW
from tests.platforms.helpers import video_file
from videochain.domain.errors import ErrorKind, PlatformError
from videochain.platforms._http import Api
from videochain.platforms.meta import OAUTH, graph_time, kind_of, pages, rupload
from videochain.platforms.meta import classify as graph_classify

URL = "https://graph.facebook.com/v27.0/1/video_reels"


def graph_error(code: int, subcode: int | None = None, **extra: object) -> httpx.Response:
    error: dict[str, object] = {"code": code, "message": "nope", **extra}
    if subcode is not None:
        error["error_subcode"] = subcode
    return httpx.Response(400, json={"error": error})


def classify(response: httpx.Response) -> PlatformError | None:
    return graph_classify(response, NOW)


@pytest.mark.parametrize(
    ("code", "subcode", "kind"),
    [
        (1, None, ErrorKind.TRANSIENT),
        (2, None, ErrorKind.TRANSIENT),
        (6000, None, ErrorKind.TRANSIENT),
        (9007, 2207027, ErrorKind.TRANSIENT),
        (-1, 2207001, ErrorKind.TRANSIENT),
        (-1, 2207032, ErrorKind.TRANSIENT),
        (-1, 2207053, ErrorKind.TRANSIENT),
        (-2, 2207003, ErrorKind.TRANSIENT),
        (24, 2207008, ErrorKind.TRANSIENT),
        (4, None, ErrorKind.LIMIT),
        (9, 2207042, ErrorKind.LIMIT),
        (17, None, ErrorKind.LIMIT),
        (32, None, ErrorKind.LIMIT),
        (341, None, ErrorKind.LIMIT),
        (368, None, ErrorKind.LIMIT),
        (613, None, ErrorKind.LIMIT),
        (80001, None, ErrorKind.LIMIT),
        (190, None, ErrorKind.AUTH),
        (102, None, ErrorKind.AUTH),
        (190, 458, ErrorKind.AUTH),
        (190, 459, ErrorKind.AUTH),
        (190, 460, ErrorKind.AUTH),
        (190, 463, ErrorKind.AUTH),
        (190, 464, ErrorKind.AUTH),
        (190, 467, ErrorKind.AUTH),
        (190, 492, ErrorKind.AUTH),
        (3, None, ErrorKind.AUTH),
        (10, None, ErrorKind.AUTH),
        (200, None, ErrorKind.AUTH),
        (299, None, ErrorKind.AUTH),
        (24, 2207006, ErrorKind.AUTH),
        (25, 2207050, ErrorKind.AUTH),
        (100, None, ErrorKind.INVALID),
        (100, 1363040, ErrorKind.INVALID),
        (100, 1363127, ErrorKind.INVALID),
        (100, 1363128, ErrorKind.INVALID),
        (100, 1363129, ErrorKind.INVALID),
        (104, None, ErrorKind.INVALID),
        (506, None, ErrorKind.INVALID),
        (352, 2207026, ErrorKind.INVALID),
        (1, 2207057, ErrorKind.INVALID),
        (100, 2207023, ErrorKind.INVALID),
        (100, 2207040, ErrorKind.INVALID),
        (36004, 2207010, ErrorKind.INVALID),
        (9004, 2207052, ErrorKind.INVALID),
        (-2, 2207020, ErrorKind.INVALID),
        (4, 2207051, ErrorKind.UNCERTAIN),
    ],
)
def test_graph_error_table(code: int, subcode: int | None, kind: ErrorKind) -> None:
    error = classify(graph_error(code, subcode))
    assert error is not None and error.kind is kind
    assert kind_of(code, subcode) is kind


def test_is_transient_marks_an_unlisted_code_transient() -> None:
    error = classify(graph_error(99999, is_transient=True))
    assert error is not None and error.kind is ErrorKind.TRANSIENT


def test_unknown_errors_fall_back_to_the_http_status() -> None:
    assert classify(graph_error(99999)) is None
    assert classify(httpx.Response(502, text="<html>")) is None


@pytest.mark.parametrize(
    ("upload_type", "kind"),
    [
        ("OffsetInvalidError", ErrorKind.TRANSIENT),
        ("PartialRequestError", ErrorKind.TRANSIENT),
        ("ProcessingFailedError", ErrorKind.UNCERTAIN),
    ],
)
def test_rupload_errors(upload_type: str, kind: ErrorKind) -> None:
    body = {"debug_info": {"retriable": False, "type": upload_type, "message": "bad offset"}}
    error = classify(httpx.Response(400, json=body))
    assert error is not None and error.kind is kind and upload_type in error.reason


def test_a_limit_waits_for_the_business_use_case_header() -> None:
    usage = {"123": [{"type": "pages", "call_count": 100, "estimated_time_to_regain_access": 7}]}
    response = httpx.Response(
        400, json={"error": {"code": 4}}, headers={"X-Business-Use-Case-Usage": json.dumps(usage)}
    )
    error = classify(response)
    assert error is not None and error.retry_after == NOW + timedelta(minutes=7)


def test_a_limit_without_the_header_uses_retry_after() -> None:
    response = httpx.Response(400, json={"error": {"code": 17}}, headers={"Retry-After": "60"})
    error = classify(response)
    assert error is not None and error.retry_after == NOW + timedelta(seconds=60)


def make_api(handler: Callable[[httpx.Request], httpx.Response]) -> Api:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Api(client, graph_classify, now=lambda: NOW, sleep=lambda s: None)


def test_rupload_sends_the_file_from_the_offset(tmp_path: Path) -> None:
    video = video_file(tmp_path, 3_000_000)  # 3 MB: more than one chunk
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        request.read()
        seen.append(request)
        return httpx.Response(200, json={"success": True})

    rupload(make_api(handler), "https://rupload.facebook.com/video-upload/v27.0/9", "SENTINEL-TOKEN", video, 10)
    (request,) = seen
    assert request.content == video.read_bytes()[10:]
    assert request.headers["Authorization"] == "OAuth SENTINEL-TOKEN"
    assert (request.headers["offset"], request.headers["file_size"]) == ("10", "3000000")
    assert "SENTINEL" not in str(request.url)


def test_a_transient_rupload_error_is_raised_at_once_for_the_next_run_to_resume(tmp_path: Path) -> None:
    video = video_file(tmp_path, 3_000_000)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        request.read()
        seen.append(request)
        return httpx.Response(503)

    with pytest.raises(PlatformError) as err:
        rupload(make_api(handler), "https://rupload.facebook.com/video-upload/v27.0/9", "SENTINEL-TOKEN", video, 10)
    assert err.value.kind is ErrorKind.TRANSIENT and len(seen) == 1


def test_a_success_body_classifies_as_none() -> None:
    assert classify(httpx.Response(200, json={"success": True})) is None
    assert classify(httpx.Response(200, json={"data": [{"id": "1"}], "paging": {}})) is None


def test_pages_follow_the_cursor_without_the_next_url() -> None:
    seen: list[httpx.URL] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url)
        if "after" not in request.url.params:
            next_url = "https://graph.facebook.com/next?access_token=SENTINEL"
            return httpx.Response(
                200, json={"data": [{"id": "1"}], "paging": {"cursors": {"after": "A"}, "next": next_url}}
            )
        return httpx.Response(200, json={"data": [{"id": "2"}], "paging": {"cursors": {"after": "B"}}})

    items = list(pages(make_api(handler), URL, {"fields": "id"}, {"Authorization": "Bearer t"}))
    assert [i["id"] for i in items] == ["1", "2"]
    assert seen[1].params["after"] == "A" and all("SENTINEL" not in str(u) for u in seen)


def test_graph_time() -> None:
    assert graph_time("2026-12-08T12:00:00+0000") == NOW
    assert graph_time(int(NOW.timestamp())) == NOW
    assert graph_time(None) is None


def test_oauth_asks_for_page_and_instagram_publishing() -> None:
    assert OAUTH.authorize_url == "https://www.facebook.com/v27.0/dialog/oauth"
    assert OAUTH.token_url == "https://graph.facebook.com/v27.0/oauth/access_token"
    assert {"pages_manage_posts", "pages_read_engagement", "instagram_content_publish"} <= set(OAUTH.scopes)
    assert OAUTH.scope_separator == ","
