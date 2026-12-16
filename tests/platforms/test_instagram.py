from __future__ import annotations

from dataclasses import replace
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
    Draft,
    Found,
    NotFound,
    Processing,
    Published,
    PublishRequest,
    Visibility,
)
from videochain.domain.ports import Platform, SupportsCatalog, SupportsDownload
from videochain.platforms.instagram import InstagramPlatform

IG, CONTAINER, MEDIA = "IG1", "C1", "1003"
TOKEN = "SENTINEL-TOKEN"
PERMALINK = "https://www.instagram.com/reel/abc/"
CDN = "https://cdn.example.com/m1.mp4"


class Graph:
    """A fake Graph API for one Instagram account, one container and one media."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.calls: list[str] = []
        self.status_code = "FINISHED"
        self.container_status = ""
        self.quota = {"quota_usage": 2, "config": {"quota_total": 50, "quota_duration": 86400}}
        self.media: dict[str, Any] = {
            "id": MEDIA,
            "caption": "A caption",
            "permalink": PERMALINK,
            "timestamp": "2026-12-08T12:00:00+0000",
            "media_type": "VIDEO",
            "media_url": CDN,
        }
        self.errors: dict[str, httpx.Response] = {}
        self.config_issue: str | list[str] = ""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        request.read()
        key = self.key(request)
        self.requests.append(request)
        self.calls.append(key)
        if key in self.errors:
            return self.errors[key]
        match key:
            case "quota":
                return httpx.Response(200, json={"data": [self.quota]})
            case "create":
                return httpx.Response(200, json={"id": CONTAINER})
            case "upload":
                return httpx.Response(200, json={"success": True})
            case "container":
                return httpx.Response(200, json={"status_code": self.status_code, "status": self.container_status})
            case "publish":
                return httpx.Response(
                    200, json={"id": MEDIA, **({"config_issue": self.config_issue} if self.config_issue else {})}
                )
            case "media":
                fields = request.url.params["fields"].split(",")
                return httpx.Response(200, json={k: v for k, v in self.media.items() if k in fields})
            case "list":
                return httpx.Response(
                    200, json={"data": [self.media, {**self.media, "id": "P2", "media_type": "IMAGE"}]}
                )
            case "cdn":
                return httpx.Response(200, content=b"video bytes")
        raise AssertionError(f"unexpected {request.method} {request.url}")

    @staticmethod
    def key(request: httpx.Request) -> str:
        url = request.url
        if url.host == "rupload.facebook.com":
            assert url.path == f"/ig-api-upload/v27.0/{CONTAINER}"
            return "upload"
        if url.host == "cdn.example.com":
            return "cdn"
        routes = {
            ("GET", f"/v27.0/{IG}/content_publishing_limit"): "quota",
            ("POST", f"/v27.0/{IG}/media"): "create",
            ("GET", f"/v27.0/{IG}/media"): "list",
            ("GET", f"/v27.0/{CONTAINER}"): "container",
            ("POST", f"/v27.0/{IG}/media_publish"): "publish",
            ("GET", f"/v27.0/{MEDIA}"): "media",
        }
        return routes[(request.method, url.path)]

    def sent(self, key: str) -> httpx.Request:
        return self.requests[self.calls.index(key)]


@pytest.fixture
def graph() -> Graph:
    return Graph()


@pytest.fixture
def tokens() -> Tokens:
    return Tokens()


@pytest.fixture
def instagram(graph: Graph, tokens: Tokens) -> InstagramPlatform:
    client = httpx.Client(transport=httpx.MockTransport(graph))
    return InstagramPlatform(client, tokens, IG, now=lambda: NOW, sleep=lambda s: None)


@pytest.fixture
def req(tmp_path: Path) -> PublishRequest:
    video = video_file(tmp_path, 10, "video.mp4")
    return request(file=video, platform="instagram", account_id=IG, visibility=Visibility.PUBLIC)


def test_it_is_a_platform_with_a_catalog_and_downloads(instagram: InstagramPlatform) -> None:
    platform: Platform = instagram
    assert platform.name == "instagram" and platform.capabilities.native_schedule is None
    assert isinstance(instagram, SupportsCatalog) and isinstance(instagram, SupportsDownload)


def test_publish_end_to_end(instagram: InstagramPlatform, graph: Graph, req: PublishRequest) -> None:
    saved: list[Checkpoint] = []
    result = instagram.publish(req, None, saved.append)
    assert result == Published(MEDIA, PERMALINK)
    assert graph.calls == ["quota", "create", "upload", "container", "publish", "media"]
    assert saved == [
        {"container_id": CONTAINER, "phase": "created"},
        {"container_id": CONTAINER, "phase": "uploaded"},
        {"container_id": CONTAINER, "phase": "published", "media_id": MEDIA},
    ]
    assert form(graph.sent("create")) == {"media_type": "REELS", "upload_type": "resumable", "caption": "A caption"}
    upload = graph.sent("upload")
    assert upload.content == b"0123456789"
    assert (upload.headers["offset"], upload.headers["file_size"]) == ("0", "10")
    assert form(graph.sent("publish")) == {"creation_id": CONTAINER}


def test_options_go_into_the_container(instagram: InstagramPlatform, graph: Graph, req: PublishRequest) -> None:
    options = {"share_to_feed": "false", "thumb_offset": "1500", "is_ai_generated": "true"}
    instagram.publish(replace(req, options=options), None, lambda _: None)
    sent = form(graph.sent("create"))
    assert (sent["share_to_feed"], sent["thumb_offset"], sent["is_ai_generated"]) == ("false", "1500", "true")


def test_a_full_quota_is_a_limit_before_any_container(
    instagram: InstagramPlatform, graph: Graph, req: PublishRequest
) -> None:
    graph.quota = {"quota_usage": 50, "config": {"quota_total": 50}}
    with pytest.raises(PlatformError) as err:
        instagram.publish(req, None, lambda _: None)
    assert err.value.kind is ErrorKind.LIMIT and graph.calls == ["quota"]


def test_processing_then_published_without_a_second_container(
    instagram: InstagramPlatform, graph: Graph, req: PublishRequest
) -> None:
    graph.status_code = "IN_PROGRESS"
    saved: list[Checkpoint] = []
    assert isinstance(instagram.publish(req, None, saved.append), Processing)
    graph.status_code = "FINISHED"
    assert instagram.publish(req, saved[-1], saved.append) == Published(MEDIA, PERMALINK)
    assert graph.calls.count("create") == 1 and graph.calls.count("upload") == 1


def test_resume_from_a_created_container_uploads_without_creating(
    instagram: InstagramPlatform, graph: Graph, req: PublishRequest
) -> None:
    instagram.publish(req, {"container_id": CONTAINER, "phase": "created"}, lambda _: None)
    assert graph.calls == ["upload", "container", "publish", "media"]


def test_resume_after_publish_only_reads_the_link(
    instagram: InstagramPlatform, graph: Graph, req: PublishRequest
) -> None:
    checkpoint = {"container_id": CONTAINER, "phase": "published", "media_id": MEDIA}
    assert instagram.publish(req, checkpoint, lambda _: None) == Published(MEDIA, PERMALINK)
    assert graph.calls == ["media"]


def test_a_failed_link_lookup_keeps_the_live_post(
    instagram: InstagramPlatform, graph: Graph, req: PublishRequest
) -> None:
    graph.errors["media"] = httpx.Response(400, json={"error": {"code": 100, "message": "boom"}})
    assert instagram.publish(req, None, lambda _: None) == Published(MEDIA, None)


def test_not_ready_on_publish_is_processing(instagram: InstagramPlatform, graph: Graph, req: PublishRequest) -> None:
    graph.errors["publish"] = httpx.Response(400, json={"error": {"code": 9007, "error_subcode": 2207027}})
    result = instagram.publish(req, {"container_id": CONTAINER, "phase": "uploaded"}, lambda _: None)
    assert isinstance(result, Processing) and graph.calls.count("publish") == 1


@pytest.mark.parametrize(
    ("status_code", "status", "kind"),
    [
        ("ERROR", "Error: 2207026 unsupported format", ErrorKind.INVALID),
        ("ERROR", "Error: 2207053 unknown upload error", ErrorKind.INVALID),
        ("ERROR", "Error: something new", ErrorKind.UNCERTAIN),
        ("EXPIRED", "", ErrorKind.INVALID),
        ("PUBLISHED", "", ErrorKind.UNCERTAIN),
    ],
)
def test_container_states(
    instagram: InstagramPlatform, graph: Graph, req: PublishRequest, status_code: str, status: str, kind: ErrorKind
) -> None:
    graph.status_code, graph.container_status = status_code, status
    with pytest.raises(PlatformError) as err:
        instagram.publish(req, {"container_id": CONTAINER, "phase": "uploaded"}, lambda _: None)
    assert err.value.kind is kind and "publish" not in graph.calls


@pytest.mark.parametrize("step", ["create", "publish"])
def test_a_server_error_on_a_creating_call_is_uncertain_and_not_retried(
    instagram: InstagramPlatform, graph: Graph, req: PublishRequest, step: str
) -> None:
    graph.errors[step] = httpx.Response(500)
    with pytest.raises(PlatformError) as err:
        instagram.publish(req, None, lambda _: None)
    assert err.value.kind is ErrorKind.UNCERTAIN and graph.calls.count(step) == 1


@pytest.mark.parametrize(
    ("code", "subcode", "kind"),
    [(190, None, ErrorKind.AUTH), (9, 2207042, ErrorKind.LIMIT), (4, 2207051, ErrorKind.UNCERTAIN)],
)
def test_graph_errors_on_publish(
    instagram: InstagramPlatform, graph: Graph, req: PublishRequest, code: int, subcode: int | None, kind: ErrorKind
) -> None:
    graph.errors["publish"] = httpx.Response(400, json={"error": {"code": code, "error_subcode": subcode}})
    with pytest.raises(PlatformError) as err:
        instagram.publish(req, {"container_id": CONTAINER, "phase": "uploaded"}, lambda _: None)
    assert err.value.kind is kind


def test_reconcile(instagram: InstagramPlatform, graph: Graph, req: PublishRequest) -> None:
    assert instagram.reconcile(req, None) == NotFound()
    checkpoint = {"container_id": CONTAINER, "phase": "uploaded"}
    assert instagram.reconcile(req, checkpoint) == NotFound()  # FINISHED: never published
    graph.status_code = "PUBLISHED"
    assert instagram.reconcile(req, checkpoint) == Found(MEDIA, PERMALINK)
    graph.media["caption"] = "something else"
    assert isinstance(instagram.reconcile(req, checkpoint), CannotTell)
    assert instagram.reconcile(req, {**checkpoint, "media_id": MEDIA}) == Found(MEDIA, PERMALINK)
    assert not {"create", "upload", "publish"} & set(graph.calls)


def test_readback(instagram: InstagramPlatform) -> None:
    post = instagram.readback(MEDIA)
    assert (post.remote_id, post.url, post.text, post.publish_at) == (MEDIA, PERMALINK, "A caption", NOW)


def test_list_own_keeps_videos(instagram: InstagramPlatform) -> None:
    assert [p.remote_id for p in instagram.list_own(IG)] == [MEDIA]


def test_download_sends_no_token_to_the_cdn(instagram: InstagramPlatform, graph: Graph, tmp_path: Path) -> None:
    dest = tmp_path / "m1.mp4"
    assert instagram.download(IG, MEDIA, dest) == dest
    assert dest.read_bytes() == b"video bytes"
    assert "Authorization" not in graph.sent("cdn").headers


def test_download_without_media_url_returns_none(instagram: InstagramPlatform, graph: Graph, tmp_path: Path) -> None:
    del graph.media["media_url"]  # licensed audio
    assert instagram.download(IG, MEDIA, tmp_path / "m1.mp4") is None
    assert "cdn" not in graph.calls


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"media": media(width=2160, height=3840)}, "media"),
        ({"media": media(fps=15.0)}, "media"),
        ({"options": {"share_to_feed": "maybe"}}, "share_to_feed"),
        ({"options": {"thumb_offset": "99999"}}, "options"),
    ],
)
def test_validate(instagram: InstagramPlatform, changes: dict[str, Any], field: str) -> None:
    assert instagram.validate(request()) == []
    assert [p.field for p in instagram.validate(request(**changes))] == [field]


def test_validate_counts_hashtags(instagram: InstagramPlatform) -> None:
    text = " ".join(f"#tag{i}" for i in range(31))
    assert [p.field for p in instagram.validate(request(draft=Draft(version=1, text=text)))] == ["text"]


def test_the_token_goes_only_in_headers_and_never_in_a_reason(
    instagram: InstagramPlatform, graph: Graph, tokens: Tokens, req: PublishRequest
) -> None:
    instagram.publish(req, None, lambda _: None)
    assert set(tokens.asked) == {("instagram", IG)}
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
    checkpoints: list[Checkpoint | None] = [
        None,
        {"container_id": CONTAINER, "phase": "created"},
        {"container_id": CONTAINER, "phase": "uploaded"},
    ]
    for step in ("quota", "create", "upload", "container", "publish", "media"):
        for body in bodies:
            graph.errors = {step: body}
            for checkpoint in checkpoints:
                try:
                    instagram.publish(req, checkpoint, lambda _: None)
                except PlatformError as err:
                    reasons.append(err.reason)
            graph.status_code = "PUBLISHED"
            result = instagram.reconcile(req, {"container_id": CONTAINER, "phase": "uploaded"})
            reasons.append(result.reason if isinstance(result, CannotTell) else "")
            graph.status_code = "FINISHED"
    assert reasons and all("SENTINEL" not in r for r in reasons)


def test_a_reel_that_lost_its_caption_is_read_back_as_empty(instagram: InstagramPlatform, graph: Graph) -> None:
    """Instagram can publish without the caption and then leaves the field out: that must not pass as a match."""
    del graph.media["caption"]
    assert instagram.readback(MEDIA).text == ""


def test_a_refused_publish_is_uncertain_when_the_reel_is_out(
    instagram: InstagramPlatform, graph: Graph, req: PublishRequest
) -> None:
    graph.errors["publish"] = httpx.Response(400, json={"error": {"code": 100, "message": "already used"}})
    with pytest.raises(PlatformError) as err:
        instagram.publish(req, None, lambda _: None)
    assert err.value.kind is ErrorKind.INVALID  # the container is still waiting, so nothing went out

    answers = iter(["FINISHED", "PUBLISHED"])

    def published(request: httpx.Request) -> httpx.Response:
        if graph.key(request) == "container":
            graph.status_code = next(answers)
        return graph(request)

    client = httpx.Client(transport=httpx.MockTransport(published))
    again = InstagramPlatform(client, Tokens(TOKEN, ("instagram", IG)), IG, lambda: NOW, sleep=lambda _: None)
    with pytest.raises(PlatformError) as err:
        again.publish(req, None, lambda _: None)
    assert err.value.kind is ErrorKind.UNCERTAIN


def test_instagrams_own_throttle_code_pauses(instagram: InstagramPlatform, graph: Graph, req: PublishRequest) -> None:
    graph.errors["create"] = httpx.Response(400, json={"error": {"code": 80002, "message": "too many calls"}})
    with pytest.raises(PlatformError) as err:
        instagram.publish(req, None, lambda _: None)
    assert err.value.kind is ErrorKind.LIMIT


@pytest.mark.parametrize(
    ("issue", "said"),
    [
        ("CAPTION_NOT_ATTACHED", "Instagram published the Reel without its text: add the text in the Instagram app"),
        ("USER_TAGGING_FAILURE", "without its tagged people"),
        ("SOMETHING_NEW", "left part of it out (SOMETHING_NEW)"),
        ("<b>odd</b> words", "left part of it out (an issue it did not name)"),
        (["CAPTION_NOT_ATTACHED", "user_tagging_failure"], "without its text: add the text in the Instagram app; "),
    ],
)
def test_a_reel_published_with_a_part_left_out_is_live_and_says_what(
    instagram: InstagramPlatform, graph: Graph, req: PublishRequest, issue: str | list[str], said: str
) -> None:
    """media_publish answers with the live Reel and `config_issue` (Oct 5 2026): Meta says reconcile, not fail.
    It is kept in the checkpoint, so a resume says it too."""
    graph.config_issue = issue
    saved: list[Checkpoint] = []
    result = instagram.publish(req, None, saved.append)
    assert isinstance(result, Published) and result.remote_id == MEDIA and said in result.dropped
    assert saved[-1]["config_issue"] == (",".join(issue) if isinstance(issue, list) else issue)
    again = instagram.publish(req, saved[-1], saved.append)
    assert isinstance(again, Published) and said in again.dropped and graph.calls.count("publish") == 1


def test_a_whole_reel_drops_nothing(instagram: InstagramPlatform, req: PublishRequest) -> None:
    saved: list[Checkpoint] = []
    assert instagram.publish(req, None, saved.append).dropped == ""
    assert "config_issue" not in saved[-1]


def test_a_paid_partnership_is_labelled_and_said_on_the_review(
    instagram: InstagramPlatform, graph: Graph, req: PublishRequest
) -> None:
    """Instagram's "Paid partnership" label (Apr 22 2026, Facebook Login only): sent when the person says so,
    named on the review either way."""
    assert "No 'Paid partnership' label" in instagram.declares(req)
    paid = replace(req, options={"is_paid_partnership": "true"})
    assert "Asks Instagram for its 'Paid partnership' label" in instagram.declares(paid)
    instagram.publish(paid, None, lambda _: None)
    assert form(graph.sent("create"))["is_paid_partnership"] == "true"
    assert [p.field for p in instagram.validate(replace(req, options={"is_paid_partnership": "yes"}))] == [
        "is_paid_partnership"
    ]


def test_no_paid_partnership_field_goes_out_unless_asked(
    instagram: InstagramPlatform, graph: Graph, req: PublishRequest
) -> None:
    instagram.publish(req, None, lambda _: None)
    assert "is_paid_partnership" not in form(graph.sent("create"))
