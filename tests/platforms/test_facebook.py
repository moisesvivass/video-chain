from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.factories import NOW, media, request
from tests.platforms.helpers import Tokens, form, video_file
from videochain.domain.errors import ErrorKind, PlatformError
from videochain.domain.models import (
    CannotTell,
    Checkpoint,
    Found,
    NotFound,
    Processing,
    Published,
    PublishRequest,
    Visibility,
)
from videochain.domain.ports import Platform, SupportsCatalog, SupportsDownload
from videochain.platforms.facebook import FacebookPlatform

PAGE, VIDEO = "PAGE1", "1001"
TOKEN = "SENTINEL-TOKEN"


def status(
    video: str = "ready", publish: str = "published", transferred: int = 0, processing: str = "complete"
) -> dict[str, Any]:
    return {
        "video_status": video,
        "uploading_phase": {"status": "complete", "bytes_transfered": transferred},
        "processing_phase": {"status": processing},
        "publishing_phase": {"status": "complete", "publish_status": publish, "publish_time": int(NOW.timestamp())},
    }


class Graph:
    """A fake Graph API for one Page and one video."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.calls: list[str] = []
        self.status = status()
        self.errors: dict[str, httpx.Response] = {}
        self.finish: dict[str, Any] = {"success": True}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        request.read()
        key = self.key(request)
        self.requests.append(request)
        self.calls.append(key)
        if key in self.errors:
            return self.errors[key]
        match key:
            case "start":
                return httpx.Response(200, json={"video_id": VIDEO, "upload_url": "https://rupload.facebook.com/x"})
            case "upload":
                return httpx.Response(200, json={"success": True})
            case "finish":
                return httpx.Response(200, json=self.finish)
            case "video":
                body = {"id": VIDEO, "status": self.status, "permalink_url": "/reel/V1", "description": "A caption"}
                return httpx.Response(200, json=body)
            case "list":
                item = {"id": "V9", "description": "old", "created_time": "2026-12-01T10:00:00+0000"}
                return httpx.Response(200, json={"data": [item]})
        raise AssertionError(f"unexpected {request.method} {request.url}")

    @staticmethod
    def key(request: httpx.Request) -> str:
        if request.url.host == "rupload.facebook.com":
            assert request.url.path == f"/video-upload/v27.0/{VIDEO}"
            return "upload"
        if request.url.path == f"/v27.0/{PAGE}/video_reels":
            return form(request)["upload_phase"] if request.method == "POST" else "list"
        assert request.url.path == f"/v27.0/{VIDEO}" and request.method == "GET"
        return "video"

    def sent(self, key: str) -> httpx.Request:
        return self.requests[self.calls.index(key)]


@pytest.fixture
def graph() -> Graph:
    return Graph()


@pytest.fixture
def facebook(graph: Graph) -> FacebookPlatform:
    client = httpx.Client(transport=httpx.MockTransport(graph))
    return FacebookPlatform(client, Tokens(), PAGE, now=lambda: NOW, sleep=lambda s: None)


@pytest.fixture
def req(tmp_path: Path) -> PublishRequest:
    video = video_file(tmp_path, 10, "video.mp4")
    return request(file=video, platform="facebook", account_id=PAGE, visibility=Visibility.PUBLIC)


def test_it_is_a_platform_with_a_catalog_and_no_download(facebook: FacebookPlatform) -> None:
    platform: Platform = facebook
    assert platform.name == "facebook"
    assert isinstance(facebook, SupportsCatalog) and not isinstance(facebook, SupportsDownload)


def test_publish_end_to_end(facebook: FacebookPlatform, graph: Graph, req: PublishRequest) -> None:
    saved: list[Checkpoint] = []
    result = facebook.publish(req, None, saved.append)
    assert result == Published(VIDEO, "https://www.facebook.com/reel/V1")
    assert graph.calls == ["start", "upload", "finish", "video"]
    assert saved == [
        {"video_id": VIDEO, "phase": "started"},
        {"video_id": VIDEO, "phase": "uploaded"},
        {"video_id": VIDEO, "phase": "finished"},
    ]
    upload = graph.sent("upload")
    assert upload.content == b"0123456789"
    assert (upload.headers["offset"], upload.headers["file_size"]) == ("0", "10")
    finish = form(graph.sent("finish"))
    assert finish == {
        "upload_phase": "finish",
        "video_id": VIDEO,
        "description": "A caption",
        "title": "A title",
        "video_state": "PUBLISHED",
    }


def test_publish_schedules_natively(facebook: FacebookPlatform, graph: Graph, req: PublishRequest) -> None:
    when = NOW + timedelta(days=2)
    graph.status = status(publish="scheduled")
    scheduled = replace(req, publish_at=when, options={"is_ai_generated": "true"})
    result = facebook.publish(scheduled, None, lambda _: None)
    assert isinstance(result, Published)
    finish = form(graph.sent("finish"))
    assert finish["video_state"] == "SCHEDULED"
    assert finish["scheduled_publish_time"] == str(int(when.timestamp()))
    assert finish["is_ai_generated"] == "true"


def test_resume_after_a_broken_upload_continues_at_the_received_offset(
    facebook: FacebookPlatform, graph: Graph, req: PublishRequest
) -> None:
    graph.status = status(video="uploading", transferred=4)
    saved: list[Checkpoint] = []
    facebook.publish(req, {"video_id": VIDEO, "phase": "started"}, saved.append)
    assert "start" not in graph.calls
    assert graph.calls[:3] == ["video", "upload", "finish"]
    upload = graph.sent("upload")
    assert upload.headers["offset"] == "4" and upload.content == b"456789"
    assert saved[-1] == {"video_id": VIDEO, "phase": "finished"}


def test_resume_after_finish_only_polls(facebook: FacebookPlatform, graph: Graph, req: PublishRequest) -> None:
    assert isinstance(facebook.publish(req, {"video_id": VIDEO, "phase": "finished"}, lambda _: None), Published)
    assert graph.calls == ["video"]


def test_processing_then_published(facebook: FacebookPlatform, graph: Graph, req: PublishRequest) -> None:
    graph.status = status(video="processing", publish="not_published", processing="in_progress")
    saved: list[Checkpoint] = []
    assert isinstance(facebook.publish(req, None, saved.append), Processing)
    graph.status = status()
    assert facebook.publish(req, saved[-1], saved.append) == Published(VIDEO, "https://www.facebook.com/reel/V1")
    assert graph.calls.count("start") == 1 and graph.calls.count("finish") == 1


def test_a_processing_error_is_a_rejection(facebook: FacebookPlatform, graph: Graph, req: PublishRequest) -> None:
    graph.status = status(video="error", processing="error")
    graph.status["processing_phase"]["error"] = {"message": "copyright"}
    with pytest.raises(PlatformError) as err:
        facebook.publish(req, {"video_id": VIDEO, "phase": "finished"}, lambda _: None)
    assert err.value.kind is ErrorKind.INVALID and "copyright" in err.value.reason


def test_an_expired_session_is_uncertain(facebook: FacebookPlatform, graph: Graph, req: PublishRequest) -> None:
    graph.status = status(video="expired")
    with pytest.raises(PlatformError) as err:
        facebook.publish(req, {"video_id": VIDEO, "phase": "finished"}, lambda _: None)
    assert err.value.kind is ErrorKind.UNCERTAIN


@pytest.mark.parametrize("step", ["start", "finish"])
def test_a_server_error_on_a_creating_call_is_uncertain_and_not_retried(
    facebook: FacebookPlatform, graph: Graph, req: PublishRequest, step: str
) -> None:
    graph.errors[step] = httpx.Response(500)
    with pytest.raises(PlatformError) as err:
        facebook.publish(req, None, lambda _: None)
    assert err.value.kind is ErrorKind.UNCERTAIN and graph.calls.count(step) == 1


def test_a_finish_that_does_not_succeed_is_uncertain(
    facebook: FacebookPlatform, graph: Graph, req: PublishRequest
) -> None:
    graph.finish = {"success": False}
    with pytest.raises(PlatformError) as err:
        facebook.publish(req, {"video_id": VIDEO, "phase": "uploaded"}, lambda _: None)
    assert err.value.kind is ErrorKind.UNCERTAIN


@pytest.mark.parametrize(
    ("code", "kind"), [(190, ErrorKind.AUTH), (4, ErrorKind.LIMIT), (100, ErrorKind.INVALID), (2, ErrorKind.TRANSIENT)]
)
def test_graph_errors_on_start(
    facebook: FacebookPlatform, graph: Graph, req: PublishRequest, code: int, kind: ErrorKind
) -> None:
    graph.errors["start"] = httpx.Response(400, json={"error": {"code": code, "message": "no"}})
    saved: list[Checkpoint] = []
    with pytest.raises(PlatformError) as err:
        facebook.publish(req, None, saved.append)
    assert err.value.kind is kind and saved == []


def test_reconcile(facebook: FacebookPlatform, graph: Graph, req: PublishRequest) -> None:
    assert facebook.reconcile(req, None) == NotFound()
    assert facebook.reconcile(req, {"video_id": VIDEO, "phase": "finished"}) == Found(
        VIDEO, "https://www.facebook.com/reel/V1"
    )
    graph.status = status(video="uploading", publish="not_published")
    assert facebook.reconcile(req, {"video_id": VIDEO, "phase": "started"}) == NotFound()
    assert isinstance(facebook.reconcile(req, {"video_id": VIDEO, "phase": "uploaded"}), CannotTell)
    graph.errors["video"] = httpx.Response(400, json={"error": {"code": 190}})
    assert isinstance(facebook.reconcile(req, {"video_id": VIDEO, "phase": "finished"}), CannotTell)
    assert "upload" not in graph.calls and "start" not in graph.calls


def test_readback(facebook: FacebookPlatform, graph: Graph) -> None:
    post = facebook.readback(VIDEO)
    assert (post.text, post.visibility, post.publish_at) == ("A caption", Visibility.PUBLIC, NOW)
    assert graph.sent("video").url.params["fields"] == "id,description,permalink_url,created_time,status"


def test_list_own(facebook: FacebookPlatform) -> None:
    posts = list(facebook.list_own(PAGE))
    assert [(p.remote_id, p.text) for p in posts] == [("V9", "old")]


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"media": media(width=2000, height=800)}, "media"),
        ({"media": media(width=540, height=900)}, "media"),
        ({"media": media(fps=20.0)}, "media"),
        ({"options": {"is_ai_generated": "yes"}}, "is_ai_generated"),
    ],
)
def test_validate(facebook: FacebookPlatform, changes: dict[str, Any], field: str) -> None:
    assert facebook.validate(request()) == []
    assert [p.field for p in facebook.validate(request(**changes))] == [field]


def test_the_token_goes_only_in_headers_and_never_in_a_reason(tmp_path: Path, req: PublishRequest) -> None:
    tokens, graph = Tokens(), Graph()
    facebook = FacebookPlatform(
        httpx.Client(transport=httpx.MockTransport(graph)), tokens, PAGE, now=lambda: NOW, sleep=lambda s: None
    )
    facebook.publish(req, None, lambda _: None)
    assert set(tokens.asked) == {("facebook", PAGE)}
    for sent in graph.requests:
        expected = "OAuth" if sent.url.host == "rupload.facebook.com" else "Bearer"
        assert sent.headers["Authorization"] == f"{expected} {TOKEN}"
        assert TOKEN not in str(sent.url)
        if expected == "Bearer":
            assert TOKEN.encode() not in sent.content

    reasons: list[str] = []
    bodies = [
        httpx.Response(400, json={"error": {"code": 190, "message": "expired"}}),
        httpx.Response(500, text="oops"),
        httpx.Response(400, json={"debug_info": {"type": "ProcessingFailedError", "message": "x"}}),
    ]
    for step in ("start", "upload", "finish", "video"):
        for body in bodies:
            graph.errors = {step: body}
            for checkpoint in (None, {"video_id": VIDEO, "phase": "started"}, {"video_id": VIDEO, "phase": "uploaded"}):
                try:
                    facebook.publish(req, checkpoint, lambda _: None)
                except PlatformError as err:
                    reasons.append(err.reason)
            result = facebook.reconcile(req, {"video_id": VIDEO, "phase": "finished"})
            reasons.append(getattr(result, "reason", ""))
    assert reasons and all("SENTINEL" not in r for r in reasons)


def test_the_review_says_facebook_cannot_add_a_paid_partnership_label(
    facebook: FacebookPlatform, req: PublishRequest
) -> None:
    """A video sent to Instagram with the label and to Facebook too: the Facebook review must not stay silent."""
    assert any("Facebook's API cannot add one" in said for said in facebook.declares(req))
