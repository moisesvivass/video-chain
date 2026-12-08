from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.factories import NOW, media, request
from tests.platforms.helpers import Tokens, body, video_file
from videochain.domain.errors import ErrorKind, PlatformError
from videochain.domain.models import (
    Checkpoint,
    Found,
    NotFound,
    Processing,
    Published,
    PublishRequest,
    Visibility,
)
from videochain.domain.ports import Platform, SupportsCatalog, SupportsDownload
from videochain.platforms.pinterest import OAUTH, PinterestPlatform

TOKEN = "SENTINEL-TOKEN"
S3 = "https://pinterest-media-upload.s3-accelerate.amazonaws.com/"
PARAMS = {"key": "uploads/k", "policy": "p", "x-amz-signature": "sig", "Content-Type": "multipart/form-data"}

type Handler = Callable[[httpx.Request], httpx.Response]


class Pinterest:
    """A fake Pinterest API and S3 bucket. Each route can be overridden; every request is recorded."""

    def __init__(self, **routes: Handler) -> None:
        self.calls: list[httpx.Request] = []
        self.media_status = "succeeded"
        self.routes: dict[str, Handler] = {
            "create_media": lambda r: httpx.Response(
                201, json={"media_id": "456", "media_type": "video", "upload_url": S3, "upload_parameters": PARAMS}
            ),
            "s3": lambda r: httpx.Response(204),
            "get_media": lambda r: httpx.Response(200, json={"media_id": "456", "status": self.media_status}),
            "create_pin": lambda r: httpx.Response(201, json={"id": "789", "title": "A title"}),
            "get_pin": lambda r: httpx.Response(200, json=PIN),
            "board_pins": lambda r: httpx.Response(200, json={"items": [], "bookmark": None}),
            "list_pins": lambda r: httpx.Response(200, json={"items": [PIN], "bookmark": None}),
            **routes,
        }

    def route(self, req: httpx.Request) -> str:
        if req.url.host != "api.pinterest.com":
            return "s3"
        method, path = req.method, req.url.path
        if path == "/v5/media" and method == "POST":
            return "create_media"
        if path.startswith("/v5/media/"):
            return "get_media"
        if path == "/v5/pins":
            return "create_pin" if method == "POST" else "list_pins"
        if path.startswith("/v5/pins/"):
            return "get_pin"
        if path.startswith("/v5/boards/"):
            return "board_pins"
        raise AssertionError(f"unexpected {method} {req.url}")

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        return self.routes[self.route(req)](req)

    def named(self, name: str) -> list[httpx.Request]:
        return [c for c in self.calls if self.route(c) == name]


PIN: dict[str, Any] = {
    "id": "789",
    "title": "A title",
    "description": "A caption",
    "board_id": "123",
    "media": {"media_type": "video", "duration": 30500},
}


def platform(server: Pinterest) -> PinterestPlatform:
    http = httpx.Client(transport=httpx.MockTransport(server))
    return PinterestPlatform(
        http, Tokens(TOKEN, ("pinterest", "acct-1")), "acct-1", now=lambda: NOW, sleep=lambda s: None
    )


@pytest.fixture
def video(tmp_path: Path) -> Path:
    return video_file(tmp_path, 10_000)


def pin_request(video: Path, **options: str) -> PublishRequest:
    return request(
        file=video, platform="pinterest", visibility=Visibility.PUBLIC, options={"board_id": "123", **options}
    )


def test_it_is_a_platform_with_a_catalog_and_no_download() -> None:
    adapter: Platform = platform(Pinterest())
    assert adapter.name == "pinterest" and adapter.capabilities.native_schedule is None
    assert isinstance(adapter, SupportsCatalog) and not isinstance(adapter, SupportsDownload)
    assert any("Trial" in note for note in adapter.capabilities.notes)


def test_oauth_spec() -> None:
    assert OAUTH.authorize_url == "https://www.pinterest.com/oauth/"
    assert OAUTH.token_url == "https://api.pinterest.com/v5/oauth/token"
    assert set(OAUTH.scopes) == {"boards:read", "boards:write", "pins:read", "pins:write"}
    assert OAUTH.scope_separator == ","


def test_happy_path(video: Path) -> None:
    server = Pinterest()
    saved: list[Checkpoint] = []
    result = platform(server).publish(pin_request(video), None, saved.append)

    assert result == Published("789", "https://www.pinterest.com/pin/789/")
    assert [server.route(c) for c in server.calls] == ["create_media", "s3", "get_media", "create_pin"]
    create_media, s3, get_media, create_pin = server.calls
    assert body(create_media) == {"media_type": "video"}
    assert get_media.url.path == "/v5/media/456"
    assert body(create_pin) == {
        "board_id": "123",
        "title": "A title",
        "description": "A caption",
        "media_source": {"source_type": "video_id", "media_id": "456", "cover_image_key_frame_time": 0},
    }
    # The S3 form carries every upload parameter and the file, and never the token.
    assert str(s3.url) == S3 and s3.method == "POST"
    assert s3.headers["content-type"].startswith("multipart/form-data")
    form = s3.read()
    for name, value in PARAMS.items():
        assert f'name="{name}"\r\n\r\n{value}'.encode() in form
    assert b'name="file"; filename="clip.mp4"' in form and video.read_bytes() in form
    assert "authorization" not in s3.headers and TOKEN.encode() not in form
    # The token goes in the Bearer header to Pinterest, nowhere else.
    for call in (create_media, get_media, create_pin):
        assert call.headers["authorization"] == f"Bearer {TOKEN}" and TOKEN not in str(call.url)
    # The media id once its file is on S3, then the pin. The S3 credential is never saved.
    assert [set(c) for c in saved] == [{"media_id"}, {"media_id", "pin_id"}]
    assert not any(str(v) for c in saved for v in c.values() if "amz" in str(v).lower())
    assert saved[0]["media_id"] == "456" and saved[-1]["pin_id"] == "789"


def test_cover_url_and_link_options(video: Path) -> None:
    server = Pinterest()
    req = pin_request(video, cover_image_url="https://example.com/c.jpg", link="https://example.com")
    platform(server).publish(req, None, lambda _: None)
    pin = body(server.named("create_pin")[0])
    assert pin["link"] == "https://example.com"
    assert pin["media_source"] == {
        "source_type": "video_id",
        "media_id": "456",
        "cover_image_url": "https://example.com/c.jpg",
    }


def test_processing_then_poll_then_published(video: Path) -> None:
    server = Pinterest()
    server.media_status = "processing"
    adapter = platform(server)
    saved: list[Checkpoint] = []
    assert adapter.publish(pin_request(video), None, saved.append) == Processing("media processing")
    assert not server.named("create_pin")

    server.media_status = "succeeded"
    result = adapter.publish(pin_request(video), saved[-1], saved.append)
    assert isinstance(result, Published) and result.remote_id == "789"
    assert len(server.named("create_media")) == 1 and len(server.named("s3")) == 1


def test_resume_after_the_upload_does_not_upload_again(video: Path) -> None:
    server = Pinterest()
    checkpoint: Checkpoint = {"media_id": "456"}
    result = platform(server).publish(pin_request(video), checkpoint, lambda _: None)
    assert isinstance(result, Published)
    assert [server.route(c) for c in server.calls] == ["get_media", "create_pin"]


def test_resume_with_a_pin_creates_nothing(video: Path) -> None:
    server = Pinterest()
    checkpoint: Checkpoint = {"media_id": "456", "pin_id": "789"}
    assert platform(server).publish(pin_request(video), checkpoint, lambda _: None) == Published(
        "789", "https://www.pinterest.com/pin/789/"
    )
    assert server.calls == []


def test_failed_media_is_invalid(video: Path) -> None:
    server = Pinterest()
    server.media_status = "failed"
    with pytest.raises(PlatformError) as err:
        platform(server).publish(pin_request(video), None, lambda _: None)
    assert err.value.kind is ErrorKind.INVALID and not server.named("create_pin")


def test_a_server_error_creating_the_pin_is_uncertain_and_not_retried(video: Path) -> None:
    server = Pinterest(create_pin=lambda r: httpx.Response(500))
    with pytest.raises(PlatformError) as err:
        platform(server).publish(pin_request(video), None, lambda _: None)
    assert err.value.kind is ErrorKind.UNCERTAIN and len(server.named("create_pin")) == 1


def test_a_server_error_registering_media_is_uncertain_and_not_retried(video: Path) -> None:
    server = Pinterest(create_media=lambda r: httpx.Response(503))
    with pytest.raises(PlatformError) as err:
        platform(server).publish(pin_request(video), None, lambda _: None)
    assert err.value.kind is ErrorKind.UNCERTAIN and len(server.calls) == 1


def test_a_flaky_s3_upload_is_retried_with_the_whole_file(video: Path) -> None:
    responses = iter([httpx.Response(503), httpx.Response(204)])
    server = Pinterest(s3=lambda r: next(responses))
    assert isinstance(platform(server).publish(pin_request(video), None, lambda _: None), Published)
    uploads = server.named("s3")
    assert len(uploads) == 2 and all(video.read_bytes() in u.read() for u in uploads)


def error(status: int, code: int | None = None, message: str = "", **headers: str) -> Handler:
    payload = {"code": code, "message": message} if code is not None else None
    return lambda r: httpx.Response(status, json=payload, headers=headers)


@pytest.mark.parametrize(
    ("response", "kind"),
    [
        (error(429, 8, "Rate limit exceeded"), ErrorKind.LIMIT),
        (error(401, 2, "Authentication failed."), ErrorKind.AUTH),
        (error(403, 3, "Missing required scope pins:write"), ErrorKind.AUTH),
        (error(403, 403, "PINNER_DATA_ACCESS_DENIED"), ErrorKind.INVALID),
        (error(403, 29, "You are not permitted to access that resource."), ErrorKind.INVALID),
        (error(400, 1, "Invalid cover image"), ErrorKind.INVALID),
        (error(404, 40, "Board not found."), ErrorKind.INVALID),
        (lambda r: httpx.Response(403, text="<Error><Code>AccessDenied</Code></Error>"), ErrorKind.INVALID),
    ],
)
def test_error_table(video: Path, response: Handler, kind: ErrorKind) -> None:
    server = Pinterest(create_pin=response)
    with pytest.raises(PlatformError) as err:
        platform(server).publish(pin_request(video), None, lambda _: None)
    assert err.value.kind is kind and len(server.named("create_pin")) == 1


def test_limit_waits_for_the_ratelimit_reset(video: Path) -> None:
    server = Pinterest(create_media=error(429, 8, "slow down", **{"x-ratelimit-reset": "60"}))
    with pytest.raises(PlatformError) as err:
        platform(server).publish(pin_request(video), None, lambda _: None)
    assert err.value.retry_after is not None and (err.value.retry_after - NOW).total_seconds() == 60


def timeout(req: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("slow", request=req)


def test_the_token_never_appears_in_an_error(video: Path) -> None:
    failures: list[dict[str, Handler]] = [
        {name: error(status, 1, "bad")}
        for name in ("create_media", "s3", "get_media", "create_pin")
        for status in (400, 401, 403, 404, 429, 500)
    ]
    failures.append({"create_pin": timeout})
    for routes in failures:
        server = Pinterest(**routes)
        with pytest.raises(PlatformError) as err:
            platform(server).publish(pin_request(video), None, lambda _: None)
        assert "SENTINEL" not in err.value.reason and "SENTINEL" not in str(err.value)
        assert all(TOKEN not in str(c.url) for c in server.calls)
        assert all("authorization" not in c.headers for c in server.named("s3"))


def test_reconcile_with_a_pin_id() -> None:
    req = request(platform="pinterest", options={"board_id": "123"})
    assert platform(Pinterest()).reconcile(req, {"pin_id": "789"}) == Found("789", "https://www.pinterest.com/pin/789/")
    gone = Pinterest(get_pin=error(404, 50, "Pin not found."))
    assert platform(gone).reconcile(req, {"pin_id": "789"}) == NotFound()


def test_reconcile_before_the_upload_finished_is_not_found_without_calls() -> None:
    server = Pinterest()
    req = request(platform="pinterest", options={"board_id": "123"})
    assert platform(server).reconcile(req, None) == NotFound()
    assert platform(server).reconcile(req, {}) == NotFound()
    assert server.calls == []


def test_reconcile_looks_for_the_pin_on_the_board() -> None:
    req = request(platform="pinterest", options={"board_id": "123"})
    checkpoint: Checkpoint = {"media_id": "456"}
    other = {**PIN, "id": "1", "title": "Something else"}
    server = Pinterest(board_pins=lambda r: httpx.Response(200, json={"items": [other, PIN], "bookmark": None}))
    assert platform(server).reconcile(req, checkpoint) == Found("789", "https://www.pinterest.com/pin/789/")
    assert server.calls[0].url.path == "/v5/boards/123/pins"
    assert platform(Pinterest()).reconcile(req, checkpoint) == NotFound()


def test_readback() -> None:
    server = Pinterest()
    post = platform(server).readback("789")
    assert (post.remote_id, post.title, post.text, post.duration_s) == ("789", "A title", "A caption", 30.5)
    assert server.calls[0].url.path == "/v5/pins/789"
    with pytest.raises(PlatformError) as err:
        platform(server).readback("../boards")
    assert err.value.kind is ErrorKind.INVALID


def test_list_own_follows_the_bookmark() -> None:
    pages = iter(
        [
            {"items": [PIN], "bookmark": "next"},
            {"items": [{**PIN, "id": "790", "media": None}], "bookmark": None},
        ]
    )
    server = Pinterest(list_pins=lambda r: httpx.Response(200, json=next(pages)))
    posts = list(platform(server).list_own("acct-1"))
    assert [p.remote_id for p in posts] == ["789", "790"] and posts[1].duration_s is None
    first, second = server.calls
    assert first.url.params["creative_types"] == "VIDEO" and "bookmark" not in first.url.params
    assert second.url.params["bookmark"] == "next"


def test_validate(video: Path) -> None:
    adapter = platform(Pinterest())
    assert adapter.validate(pin_request(video)) == []
    missing = request(file=video, options={})
    assert [p.field for p in adapter.validate(missing)] == ["options.board_id"]
    bad = request(file=Path("clip.webm"), media=media(), options={"board_id": "x/1", "cover_key_frame_s": "-1"})
    assert [p.field for p in adapter.validate(bad)] == ["options.board_id", "options.cover_key_frame_s", "file"]
