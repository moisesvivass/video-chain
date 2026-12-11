from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.factories import NOW, request
from tests.platforms.helpers import Tokens, body, video_file
from videochain.domain.errors import ErrorKind, PlatformError
from videochain.domain.models import CannotTell, Draft, Found, NotFound, Processing, Published, Visibility
from videochain.domain.ports import Platform, SupportsCatalog, SupportsDownload
from videochain.platforms.youtube import OAUTH, YouTubePlatform, _seconds

TOKEN = "tok"
SESSION = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=S1"
KIB256 = 256 * 1024
SIZE = 2 * KIB256 + 1000  # three chunks: two full, one short


def error(status: int, reason: str) -> httpx.Response:
    body = {"error": {"code": status, "message": f"{reason} happened", "errors": [{"reason": reason}]}}
    return httpx.Response(status, json=body)


@dataclass
class FakeYouTube:
    """Just enough of YouTube: a resumable upload session and videos.list."""

    total: int = SIZE
    received: int = 0
    sessions: int = 0
    upload_status: str = "processed"
    processing_status: str = ""  # "" follows upload_status
    video_exists: bool = True
    requests: list[httpx.Request] = field(default_factory=list)
    fail: dict[str, httpx.Response] = field(default_factory=dict)  # "METHOD path" -> response

    def video(self) -> dict[str, Any]:
        return {
            "id": "vid1",
            "snippet": {"title": "A title", "description": "A caption"},
            "status": {"privacyStatus": "private", "uploadStatus": self.upload_status},
            "contentDetails": {"duration": "PT30S"},
            "processingDetails": {"processingStatus": self.processing_status or self.upload_status},
        }

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        key = f"{req.method} {req.url.path}"
        if key in self.fail:
            return self.fail[key]
        if key == "POST /upload/youtube/v3/videos":
            self.sessions += 1
            return httpx.Response(200, headers={"Location": SESSION})
        if key == "PUT /upload/youtube/v3/videos":
            return self.put(req)
        if key == "GET /youtube/v3/videos":
            return httpx.Response(200, json={"items": [self.video()] if self.video_exists else []})
        raise AssertionError(f"unexpected {key}")

    def put(self, req: httpx.Request) -> httpx.Response:
        content_range = req.headers["Content-Range"]
        if match := re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", content_range):
            start, end, total = map(int, match.groups())
            assert (start, total) == (self.received, self.total)
            assert len(req.content) == end - start + 1
            self.received = end + 1
        else:
            assert content_range == f"bytes */{self.total}" and req.content == b""
        if self.received == self.total:
            return httpx.Response(201, json=self.video())
        headers = {"Range": f"bytes=0-{self.received - 1}"} if self.received else {}
        return httpx.Response(308, headers=headers)

    def calls(self, method: str, path: str) -> list[httpx.Request]:
        return [r for r in self.requests if r.method == method and r.url.path == path]


@pytest.fixture
def fake() -> FakeYouTube:
    return FakeYouTube()


def platform(handler: Callable[[httpx.Request], httpx.Response], token: str = TOKEN) -> YouTubePlatform:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    yt = YouTubePlatform(client, Tokens(token, ("youtube", "acct-1")), "acct-1", now=lambda: NOW, sleep=lambda s: None)
    yt.chunk_size = KIB256
    return yt


@pytest.fixture
def video(tmp_path: Path) -> Path:
    return video_file(tmp_path, SIZE)


def uploads(fake: FakeYouTube) -> list[httpx.Request]:
    return [r for r in fake.calls("PUT", "/upload/youtube/v3/videos") if "*" not in r.headers["Content-Range"]]


def test_it_is_a_platform_with_a_catalog_and_no_download(fake: FakeYouTube) -> None:
    yt: Platform = platform(fake)
    assert yt.name == "youtube"
    assert isinstance(yt, SupportsCatalog) and not isinstance(yt, SupportsDownload)


def test_oauth_asks_for_upload_and_read_only() -> None:
    assert OAUTH.scopes == (
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube.readonly",
    )
    assert OAUTH.pkce == "S256" and OAUTH.token_url == "https://oauth2.googleapis.com/token"


def test_happy_path_opens_one_session_uploads_in_chunks_and_publishes(fake: FakeYouTube, video: Path) -> None:
    saved: list[object] = []
    result = platform(fake).publish(request(file=video, visibility=Visibility.UNLISTED), None, saved.append)

    assert result == Published("vid1", "https://www.youtube.com/watch?v=vid1")
    (post,) = fake.calls("POST", "/upload/youtube/v3/videos")
    assert post.url.params["uploadType"] == "resumable"
    assert post.url.params["part"] == "snippet,status,paidProductPlacementDetails"
    assert post.url.params["notifySubscribers"] == "true"
    assert post.headers["X-Upload-Content-Length"] == str(SIZE)
    assert post.headers["X-Upload-Content-Type"] == "video/mp4"
    sent = body(post)
    assert sent["snippet"] == {
        "title": "A title",
        "description": "A caption",
        "tags": ["one", "two"],
        "categoryId": "22",
    }
    assert sent["status"] == {
        "privacyStatus": "unlisted",
        "selfDeclaredMadeForKids": False,
        "containsSyntheticMedia": False,
    }
    assert sent["paidProductPlacementDetails"] == {"hasPaidProductPlacement": False}

    ranges = [r.headers["Content-Range"] for r in uploads(fake)]
    assert ranges == [
        f"bytes 0-{KIB256 - 1}/{SIZE}",
        f"bytes {KIB256}-{2 * KIB256 - 1}/{SIZE}",
        f"bytes {2 * KIB256}-{SIZE - 1}/{SIZE}",
    ]
    assert b"".join(r.content for r in uploads(fake)) == video.read_bytes()
    assert saved == [{"session": SESSION, "total": SIZE}, {"session": SESSION, "total": SIZE, "video_id": "vid1"}]
    (poll,) = fake.calls("GET", "/youtube/v3/videos")
    assert poll.url.params["part"] == "status,processingDetails"


def test_options_reach_the_request(fake: FakeYouTube, video: Path) -> None:
    options = {
        "category_id": "10",
        "made_for_kids": "true",
        "synthetic_media": "true",
        "paid_placement": "true",
        "notify_subscribers": "false",
    }
    platform(fake).publish(request(file=video, options=options), None, lambda _: None)
    (post,) = fake.calls("POST", "/upload/youtube/v3/videos")
    sent = body(post)
    assert post.url.params["notifySubscribers"] == "false"
    assert sent["snippet"]["categoryId"] == "10"
    assert sent["status"]["selfDeclaredMadeForKids"] is True and sent["status"]["containsSyntheticMedia"] is True
    assert sent["paidProductPlacementDetails"] == {"hasPaidProductPlacement": True}


def test_a_scheduled_video_is_private_with_publish_at(fake: FakeYouTube, video: Path) -> None:
    when = datetime(2026, 12, 20, 15, 0, tzinfo=UTC)
    platform(fake).publish(request(file=video, visibility=Visibility.PUBLIC, publish_at=when), None, lambda _: None)
    sent = body(fake.calls("POST", "/upload/youtube/v3/videos")[0])
    assert sent["status"]["privacyStatus"] == "private"
    assert sent["status"]["publishAt"] == "2026-12-20T15:00:00Z"


def test_resume_asks_the_session_and_continues_without_a_second_session(fake: FakeYouTube, video: Path) -> None:
    fake.received = KIB256
    saved: list[object] = []
    result = platform(fake).publish(request(file=video), {"session": SESSION, "total": SIZE}, saved.append)
    assert isinstance(result, Published)
    assert fake.sessions == 0
    first = fake.calls("PUT", "/upload/youtube/v3/videos")[0]
    assert first.headers["Content-Range"] == f"bytes */{SIZE}" and first.headers["Content-Length"] == "0"
    assert uploads(fake)[0].headers["Content-Range"].startswith(f"bytes {KIB256}-")
    assert saved == [{"session": SESSION, "total": SIZE, "video_id": "vid1"}]


def test_resume_of_a_finished_upload_uploads_nothing(fake: FakeYouTube, video: Path) -> None:
    fake.received = SIZE
    result = platform(fake).publish(request(file=video), {"session": SESSION, "total": SIZE}, lambda _: None)
    assert isinstance(result, Published) and fake.sessions == 0 and uploads(fake) == []


def test_an_expired_saved_session_is_uncertain_and_never_starts_a_second_upload(fake: FakeYouTube, video: Path) -> None:
    """The session may have finished (a video exists) before the run that saved it died."""
    gone = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=OLD"

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(404) if req.url == gone else fake(req)

    saved: list[object] = []
    with pytest.raises(PlatformError) as err:
        platform(handler).publish(request(file=video), {"session": gone, "total": SIZE}, saved.append)
    assert err.value.kind is ErrorKind.UNCERTAIN
    assert fake.sessions == 0 and saved == []


def test_processing_then_poll_then_published(fake: FakeYouTube, video: Path) -> None:
    fake.upload_status = "uploaded"
    saved: list[Any] = []
    yt = platform(fake)
    assert isinstance(yt.publish(request(file=video), None, saved.append), Processing)
    fake.requests.clear()
    fake.upload_status = "processed"
    assert yt.publish(request(file=video), saved[-1], saved.append) == Published(
        "vid1", "https://www.youtube.com/watch?v=vid1"
    )
    assert [f"{r.method} {r.url.path}" for r in fake.requests] == ["GET /youtube/v3/videos"]


def test_a_rejected_video_fails(fake: FakeYouTube, video: Path) -> None:
    fake.upload_status = "rejected"
    with pytest.raises(PlatformError) as err:
        platform(fake).publish(request(file=video), {"video_id": "vid1"}, lambda _: None)
    assert err.value.kind is ErrorKind.INVALID


@pytest.mark.parametrize(
    ("status", "reason", "kind"),
    [
        (403, "quotaExceeded", ErrorKind.LIMIT),
        (400, "uploadLimitExceeded", ErrorKind.LIMIT),
        (403, "rateLimitExceeded", ErrorKind.LIMIT),
        (403, "userRateLimitExceeded", ErrorKind.LIMIT),
        (401, "authError", ErrorKind.AUTH),
        (401, "expired", ErrorKind.AUTH),
        (403, "forbidden", ErrorKind.AUTH),
        (403, "forbiddenPrivacySetting", ErrorKind.INVALID),
        (403, "forbiddenLicenseSetting", ErrorKind.INVALID),
        (400, "invalidTitle", ErrorKind.INVALID),
        (400, "invalidPublishAt", ErrorKind.INVALID),
        (400, "required", ErrorKind.INVALID),
        (413, "uploadTooLarge", ErrorKind.INVALID),
        (501, "notImplemented", ErrorKind.INVALID),
        (409, "conflict", ErrorKind.TRANSIENT),
    ],
)
def test_error_table(fake: FakeYouTube, video: Path, status: int, reason: str, kind: ErrorKind) -> None:
    fake.fail["POST /upload/youtube/v3/videos"] = error(status, reason)
    with pytest.raises(PlatformError) as err:
        platform(fake).publish(request(file=video), None, lambda _: None)
    assert err.value.kind is kind and reason in err.value.reason
    assert len(fake.requests) == (4 if kind is ErrorKind.TRANSIENT else 1)


def test_quota_waits_for_midnight_pacific_and_the_channel_cap_for_a_day(fake: FakeYouTube, video: Path) -> None:
    fake.fail["POST /upload/youtube/v3/videos"] = error(403, "quotaExceeded")
    with pytest.raises(PlatformError) as err:
        platform(fake).publish(request(file=video), None, lambda _: None)
    assert err.value.retry_after == datetime(2026, 12, 9, 8, 0, tzinfo=UTC)  # 00:00 PST
    fake.fail["POST /upload/youtube/v3/videos"] = error(400, "uploadLimitExceeded")
    with pytest.raises(PlatformError) as err:
        platform(fake).publish(request(file=video), None, lambda _: None)
    assert err.value.retry_after == NOW + timedelta(hours=24)


def test_a_server_error_opening_the_session_is_tried_again(fake: FakeYouTube, video: Path) -> None:
    """A session without bytes is no video, so nothing can be on the channel and nobody has to look."""
    fake.fail["POST /upload/youtube/v3/videos"] = error(503, "backendError")
    with pytest.raises(PlatformError) as err:
        platform(fake).publish(request(file=video), None, lambda _: None)
    assert err.value.kind is ErrorKind.TRANSIENT and fake.sessions == 0 and len(fake.requests) == 4


def test_a_server_error_on_a_chunk_is_retried(fake: FakeYouTube, video: Path) -> None:
    flaky = iter([httpx.Response(503)])

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "PUT" and "*" not in req.headers["Content-Range"]:
            failure = next(flaky, None)
            if failure is not None:
                return failure
        return fake(req)

    assert isinstance(platform(handler).publish(request(file=video), None, lambda _: None), Published)


def test_a_session_uri_off_google_is_refused(video: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"Location": "https://evil.example.com/upload"})

    with pytest.raises(PlatformError) as err:
        platform(handler).publish(request(file=video), None, lambda _: None)
    assert err.value.kind is ErrorKind.UNCERTAIN


def test_reconcile(fake: FakeYouTube) -> None:
    yt, req, session = platform(fake), request(), {"session": SESSION, "total": SIZE}
    assert yt.reconcile(req, None) == NotFound()
    assert yt.reconcile(req, session) == NotFound()  # incomplete upload: no video
    fake.received = SIZE
    assert yt.reconcile(req, session) == Found("vid1", "https://www.youtube.com/watch?v=vid1")
    assert yt.reconcile(req, {**session, "video_id": "vid1"}) == Found("vid1", "https://www.youtube.com/watch?v=vid1")
    fake.video_exists = False
    assert yt.reconcile(req, {**session, "video_id": "vid1"}) == NotFound()
    fake.fail["PUT /upload/youtube/v3/videos"] = httpx.Response(404)
    assert isinstance(yt.reconcile(req, session), CannotTell)
    assert fake.sessions == 0 and uploads(fake) == []


def test_readback(fake: FakeYouTube) -> None:
    fake.video = lambda: {  # type: ignore[method-assign]
        "id": "vid1",
        "snippet": {"title": "T", "description": "D"},
        "status": {"privacyStatus": "private", "publishAt": "2026-12-20T15:00:00Z"},
        "contentDetails": {"duration": "PT1M30S"},
    }
    post = platform(fake).readback("vid1")
    assert (post.title, post.text, post.visibility, post.duration_s) == ("T", "D", Visibility.PRIVATE, 90.0)
    assert post.publish_at == datetime(2026, 12, 20, 15, 0, tzinfo=UTC)
    assert fake.requests[0].url.params["part"] == "snippet,status,contentDetails"
    fake.video_exists = False
    with pytest.raises(PlatformError):
        platform(fake).readback("vid1")


@pytest.mark.parametrize(
    ("text", "seconds"),
    [("PT30S", 30.0), ("PT1H2M3S", 3723.0), ("P1DT1S", 86401.0), ("P0D", 0.0), ("PT4M", 240.0), ("nope", None)],
)
def test_iso_durations(text: str, seconds: float | None) -> None:
    assert _seconds(text) == seconds


def test_list_own_pages_through_the_uploads_playlist() -> None:
    pages = {
        None: {
            "items": [{"contentDetails": {"videoId": "a"}}, {"contentDetails": {"videoId": "b"}}],
            "nextPageToken": "p2",
        },
        "p2": {"items": [{"contentDetails": {"videoId": "c"}}]},
    }

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/youtube/v3/channels":
            assert req.url.params["mine"] == "true"
            return httpx.Response(200, json={"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UU1"}}}]})
        if req.url.path == "/youtube/v3/playlistItems":
            assert req.url.params["playlistId"] == "UU1" and req.url.params["maxResults"] == "50"
            return httpx.Response(200, json=pages[req.url.params.get("pageToken")])
        ids = req.url.params["id"].split(",")
        items = [{"id": i, "snippet": {"title": i}, "status": {"privacyStatus": "public"}} for i in ids if i != "b"]
        return httpx.Response(200, json={"items": items})

    posts = list(platform(handler).list_own("acct-1"))
    assert [p.remote_id for p in posts] == ["a", "c"]  # b was deleted
    assert posts[0].visibility is Visibility.PUBLIC


def test_validate(fake: FakeYouTube) -> None:
    yt = platform(fake)
    assert yt.validate(request()) == []
    problems = yt.validate(
        request(
            draft=Draft(version=1, text="a <b>", title="x>y", tags=("t" * 300, "u" * 300)),
            visibility=Visibility.UNLISTED,
            publish_at=NOW + timedelta(days=1),
            options={"category_id": "music", "made_for_kids": "yes"},
        )
    )
    assert {p.field for p in problems} == {"title", "text", "tags", "publish_at", "category_id", "made_for_kids"}


def test_the_token_goes_only_in_the_auth_header_and_never_into_a_reason(fake: FakeYouTube, video: Path) -> None:
    def leaky(status: int) -> httpx.Response:
        body = {"error": {"code": status, "message": "nope", "errors": [{"reason": "x"}]}}
        return httpx.Response(status, json=body)

    sentinel = "SENTINEL-TOKEN"
    platform(fake, sentinel).publish(request(file=video), None, lambda _: None)
    reasons: list[str] = []
    for status in (400, 401, 403, 404, 413, 429, 500, 501):
        for key in ("POST /upload/youtube/v3/videos", "PUT /upload/youtube/v3/videos", "GET /youtube/v3/videos"):
            fake.fail = {key: leaky(status)}
            yt = platform(fake, sentinel)
            for checkpoint in (None, {"session": SESSION, "total": SIZE}):
                try:
                    yt.publish(request(file=video), checkpoint, lambda _: None)
                except PlatformError as exc:
                    reasons.append(str(exc))
            try:
                yt.readback("vid1")
            except PlatformError as exc:
                reasons.append(str(exc))
    assert reasons and not any("SENTINEL" in r for r in reasons)
    for req in fake.requests:
        assert req.headers["Authorization"] == f"Bearer {sentinel}"
        assert "SENTINEL" not in str(req.url) and b"SENTINEL" not in req.content


def test_a_live_video_whose_processing_details_are_gone_is_published(fake: FakeYouTube, video: Path) -> None:
    """Google's "terminated" means only that the processing information is no longer available."""
    fake.processing_status = "terminated"
    result = platform(fake).publish(request(file=video), {"video_id": "vid1"}, lambda _: None)
    assert result == Published("vid1", "https://www.youtube.com/watch?v=vid1")


def test_a_chunk_that_arrived_before_the_error_is_not_sent_again(fake: FakeYouTube, video: Path) -> None:
    lost = iter([True])

    def handler(req: httpx.Request) -> httpx.Response:
        answer = fake(req)  # YouTube keeps the bytes (the fake refuses a repeated chunk)
        is_chunk = req.method == "PUT" and "*" not in req.headers["Content-Range"]
        return httpx.Response(503) if is_chunk and fake.received == SIZE and next(lost, False) else answer

    assert platform(handler).publish(request(file=video), None, lambda _: None) == Published(
        "vid1", "https://www.youtube.com/watch?v=vid1"
    )
    assert fake.sessions == 1


def test_the_review_names_the_channel_and_every_declaration() -> None:
    def channels(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/channels") and request.url.params["part"] == "snippet"
        return httpx.Response(200, json={"items": [{"snippet": {"title": "Bread", "customUrl": "@bread"}}]})

    assert platform(channels).account_name() == "Bread (@bread)"
    assert platform(lambda request: httpx.Response(200, json={})).account_name() == ""  # no channel yet
    usual = platform(channels).declares(request())
    assert "It has no paid promotion" in usual and "Your subscribers are notified" in usual
    changed = platform(channels).declares(
        request(options={"paid_placement": "true", "synthetic_media": "true", "category_id": "10"})
    )
    assert "It includes a paid promotion" in changed and "Its category is YouTube's number 10" in changed


def test_the_account_is_asked_once_while_a_person_waits() -> None:
    calls: list[httpx.Request] = []

    def down(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(503)

    with pytest.raises(PlatformError):
        platform(down).account_name()
    assert len(calls) == 1
