from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.factories import NOW, media, request
from tests.platforms.helpers import Tokens, body, video_file
from videochain.domain.errors import ErrorKind, PlatformError
from videochain.domain.models import (
    CannotTell,
    Checkpoint,
    Draft,
    Found,
    Label,
    NotFound,
    Processing,
    Published,
    PublishRequest,
    Visibility,
)
from videochain.domain.ports import Platform, SupportsCatalog, SupportsDownload
from videochain.platforms import tiktok
from videochain.platforms.tiktok import BRANDED_POLICY, CHUNK, MUSIC_USAGE, TikTokPlatform, _chunks

TOKEN = "SENTINEL-TOKEN"
UPLOAD_URL = "https://open-upload.tiktokapis.com/video/?upload_id=1&upload_token=signed"
OK = {"code": "ok", "message": "", "log_id": "x"}


def ok(data: dict[str, Any] | None = None, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json={"data": data or {}, "error": OK})


def err(status: int, code: str) -> httpx.Response:
    return httpx.Response(status, json={"data": {}, "error": {"code": code, "message": "nope", "log_id": "x"}})


class FakeTikTok:
    """Answers like TikTok and records every request."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.privacy = ["PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "SELF_ONLY"]
        self.statuses: list[dict[str, Any]] = [{"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [7]}]
        self.override: dict[str, httpx.Response] = {}

    def paths(self) -> list[str]:
        return [r.url.path for r in self.requests]

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        path = req.url.path
        if path in self.override:
            return self.override[path]
        if path.endswith("/creator_info/query/"):
            return ok(
                {
                    "creator_username": "maker",
                    "privacy_level_options": self.privacy,
                    "comment_disabled": True,
                    "max_video_post_duration_sec": 600,
                }
            )
        if path.endswith("/video/init/"):
            return ok({"publish_id": "v_pub_file~1", "upload_url": UPLOAD_URL})
        if req.url.host == "open-upload.tiktokapis.com":
            return httpx.Response(201)
        if path.endswith("/status/fetch/"):
            return ok(self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0])
        if path.endswith("/video/query/"):
            video = {
                "id": "7",
                "share_url": "https://tiktok.com/v/7?u_code=x&client_key=SENTINEL-KEY",
                "video_description": "A caption",
                "duration": 30,
            }
            return ok({"videos": [video]})
        if path.endswith("/video/list/"):
            cursor = body(req).get("cursor")
            ids = ["2"] if cursor else ["9"]
            return ok({"videos": [{"id": i} for i in ids], "cursor": 123, "has_more": not cursor})
        raise AssertionError(f"unexpected {req.method} {req.url}")


@pytest.fixture
def fake() -> FakeTikTok:
    return FakeTikTok()


@pytest.fixture
def platform(fake: FakeTikTok) -> TikTokPlatform:
    http = httpx.Client(transport=httpx.MockTransport(fake))
    return TikTokPlatform(http, Tokens(TOKEN, ("tiktok", "acct-1")), "acct-1", now=lambda: NOW, sleep=lambda s: None)


def tt_request(tmp_path: Path, size: int = 1000, **changes: Any) -> PublishRequest:
    return request(platform="tiktok", file=video_file(tmp_path, size), **changes)


def test_it_is_a_platform_with_a_catalog_and_no_download(platform: TikTokPlatform) -> None:
    as_platform: Platform = platform
    assert as_platform.name == "tiktok"
    assert isinstance(platform, SupportsCatalog)
    assert not isinstance(platform, SupportsDownload)
    assert platform.capabilities.native_schedule is None
    assert any("SELF_ONLY" in note for note in platform.capabilities.notes)


def test_oauth_spec() -> None:
    spec = tiktok.OAUTH
    assert (spec.pkce, spec.client_id_param, spec.scope_separator) == ("hex", "client_key", ",")
    assert spec.scopes == ("video.publish", "video.upload", "video.list")


def test_happy_path_queries_creator_inits_uploads_and_polls(
    platform: TikTokPlatform, fake: FakeTikTok, tmp_path: Path
) -> None:
    saved: list[Checkpoint] = []
    result = platform.publish(tt_request(tmp_path, visibility=Visibility.PUBLIC), None, saved.append)
    assert result == Published("7", "https://www.tiktok.com/@maker/video/7")
    assert fake.paths() == [
        "/v2/post/publish/creator_info/query/",
        "/v2/post/publish/video/init/",
        "/video/",
        "/v2/post/publish/status/fetch/",
    ]
    init = body(fake.requests[1])
    assert init["source_info"] == {
        "source": "FILE_UPLOAD",
        "video_size": 1000,
        "chunk_size": 1000,
        "total_chunk_count": 1,
    }
    assert init["post_info"] == {
        "privacy_level": "PUBLIC_TO_EVERYONE",
        "title": "A caption",
        "disable_comment": True,
        "brand_organic_toggle": False,
        "brand_content_toggle": False,
    }
    upload = fake.requests[2]
    assert str(upload.url) == UPLOAD_URL and upload.method == "PUT"
    assert upload.headers["Content-Range"] == "bytes 0-999/1000"
    assert upload.headers["Content-Type"] == "video/mp4"
    assert body(fake.requests[3]) == {"publish_id": "v_pub_file~1"}
    assert saved[0]["publish_id"] == "v_pub_file~1" and saved[0]["next_chunk"] == 0
    assert saved[-1]["next_chunk"] == 1


def test_options_reach_post_info(platform: TikTokPlatform, fake: FakeTikTok, tmp_path: Path) -> None:
    options = {"is_aigc": "true", "disable_duet": "false", "video_cover_timestamp_ms": "1500"}
    platform.publish(tt_request(tmp_path, options=options), None, lambda _: None)
    info = body(fake.requests[1])["post_info"]
    assert info["privacy_level"] == "SELF_ONLY"
    assert (info["is_aigc"], info["disable_duet"], info["video_cover_timestamp_ms"]) == (True, False, 1500)


def test_a_file_under_two_chunks_goes_whole() -> None:
    """TikTok refuses one chunk whose size is not the file's."""
    for size in (1, CHUNK, CHUNK + 1, 2 * CHUNK - 1):
        assert _chunks(size) == (size, 1)
    assert _chunks(2 * CHUNK) == (CHUNK, 2)


def test_large_file_goes_in_chunks_with_a_larger_last_one(
    platform: TikTokPlatform, fake: FakeTikTok, tmp_path: Path
) -> None:
    size = 2 * CHUNK + 123
    platform.publish(tt_request(tmp_path, size=size), None, lambda _: None)
    init = body(fake.requests[1])["source_info"]
    assert (init["chunk_size"], init["total_chunk_count"]) == (CHUNK, 2)
    puts = [r for r in fake.requests if r.method == "PUT"]
    assert [r.headers["Content-Range"] for r in puts] == [
        f"bytes 0-{CHUNK - 1}/{size}",
        f"bytes {CHUNK}-{size - 1}/{size}",
    ]
    assert len(puts[1].content) == CHUNK + 123


def test_resume_from_a_checkpoint_does_not_init_again(
    platform: TikTokPlatform, fake: FakeTikTok, tmp_path: Path
) -> None:
    size = 2 * CHUNK
    checkpoint: Checkpoint = {
        "publish_id": "v_pub_file~1",
        "upload_url": UPLOAD_URL,
        "next_chunk": 1,
        "username": "maker",
    }
    saved: list[Checkpoint] = []
    result = platform.publish(tt_request(tmp_path, size=size), checkpoint, saved.append)
    assert isinstance(result, Published)
    assert fake.paths() == ["/video/", "/v2/post/publish/status/fetch/"]
    assert fake.requests[0].headers["Content-Range"] == f"bytes {CHUNK}-{size - 1}/{size}"
    assert saved[-1]["next_chunk"] == 2


def test_processing_then_poll_then_published(platform: TikTokPlatform, fake: FakeTikTok, tmp_path: Path) -> None:
    fake.statuses = [{"status": "PROCESSING_UPLOAD"}, {"status": "PUBLISH_COMPLETE"}]
    saved: list[Checkpoint] = []
    req = tt_request(tmp_path)
    assert platform.publish(req, None, saved.append) == Processing("processing_upload")
    assert platform.publish(req, saved[-1], saved.append) == Published("v_pub_file~1")
    assert fake.paths().count("/v2/post/publish/video/init/") == 1


def test_public_post_waits_for_its_video_id(platform: TikTokPlatform, fake: FakeTikTok, tmp_path: Path) -> None:
    fake.statuses = [{"status": "PUBLISH_COMPLETE"}]
    result = platform.publish(tt_request(tmp_path, visibility=Visibility.PUBLIC), None, lambda _: None)
    assert isinstance(result, Processing)


def test_a_failed_status_is_invalid_with_the_reason(platform: TikTokPlatform, fake: FakeTikTok, tmp_path: Path) -> None:
    fake.statuses = [{"status": "FAILED", "fail_reason": "duration_check_failed"}]
    with pytest.raises(PlatformError) as error:
        platform.publish(tt_request(tmp_path), None, lambda _: None)
    assert error.value.kind is ErrorKind.INVALID and "duration_check_failed" in error.value.reason


def test_visibility_must_be_offered_by_creator_info(platform: TikTokPlatform, fake: FakeTikTok, tmp_path: Path) -> None:
    fake.privacy = ["FOLLOWER_OF_CREATOR", "MUTUAL_FOLLOW_FRIENDS", "SELF_ONLY"]
    with pytest.raises(PlatformError) as error:
        platform.publish(tt_request(tmp_path, visibility=Visibility.PUBLIC), None, lambda _: None)
    assert error.value.kind is ErrorKind.INVALID
    assert "/v2/post/publish/video/init/" not in fake.paths()


def test_creator_duration_cap_stops_before_init(platform: TikTokPlatform, fake: FakeTikTok, tmp_path: Path) -> None:
    with pytest.raises(PlatformError) as error:
        platform.publish(tt_request(tmp_path, media=media(duration_s=601)), None, lambda _: None)
    assert error.value.kind is ErrorKind.INVALID
    assert "/v2/post/publish/video/init/" not in fake.paths()


CREATOR = "/v2/post/publish/creator_info/query/"
INIT = "/v2/post/publish/video/init/"


@pytest.mark.parametrize(
    ("path", "response", "kind", "wait"),
    [
        (INIT, err(429, "rate_limit_exceeded"), ErrorKind.LIMIT, timedelta(seconds=60)),
        (INIT, err(403, "spam_risk_too_many_posts"), ErrorKind.LIMIT, timedelta(hours=24)),
        (CREATOR, err(200, "spam_risk_too_many_posts"), ErrorKind.LIMIT, timedelta(hours=24)),
        (INIT, err(403, "spam_risk_too_many_pending_share"), ErrorKind.LIMIT, timedelta(hours=24)),
        (CREATOR, err(200, "reached_active_user_cap"), ErrorKind.LIMIT, timedelta(hours=24)),
        (CREATOR, err(401, "access_token_invalid"), ErrorKind.AUTH, None),
        (INIT, err(401, "scope_not_authorized"), ErrorKind.AUTH, None),
        (INIT, err(400, "scope_permission_missed"), ErrorKind.AUTH, None),
        (INIT, err(403, "unaudited_client_can_only_post_to_private_accounts"), ErrorKind.INVALID, None),
        (INIT, err(403, "privacy_level_option_mismatch"), ErrorKind.INVALID, None),
        (INIT, err(403, "url_ownership_unverified"), ErrorKind.INVALID, None),
        (INIT, err(400, "invalid_param"), ErrorKind.INVALID, None),
        (INIT, err(400, "invalid_params"), ErrorKind.INVALID, None),
        (INIT, err(400, "invalid_file_upload"), ErrorKind.INVALID, None),
        (CREATOR, err(200, "spam_risk_user_banned_from_posting"), ErrorKind.INVALID, None),
        (INIT, err(403, "spam_risk_text"), ErrorKind.INVALID, None),
        (INIT, err(403, "spam_risk"), ErrorKind.INVALID, None),
        (INIT, err(500, "internal_error"), ErrorKind.UNCERTAIN, None),
        (CREATOR, err(500, "internal_error"), ErrorKind.TRANSIENT, None),
        (INIT, err(200, "something_new"), ErrorKind.UNCERTAIN, None),
        (CREATOR, err(200, "something_new"), ErrorKind.INVALID, None),
        ("/v2/post/publish/status/fetch/", err(400, "invalid_publish_id"), ErrorKind.INVALID, None),
        (
            "/v2/post/publish/status/fetch/",
            err(400, "token_not_authorized_for_specified_publish_id"),
            ErrorKind.INVALID,
            None,
        ),
        ("/video/", httpx.Response(403), ErrorKind.UNCERTAIN, None),  # after init: the post exists
        ("/video/", httpx.Response(404), ErrorKind.UNCERTAIN, None),
        ("/video/", httpx.Response(416), ErrorKind.UNCERTAIN, None),
        ("/video/", httpx.Response(503), ErrorKind.TRANSIENT, None),
    ],
)
def test_error_table(
    platform: TikTokPlatform,
    fake: FakeTikTok,
    tmp_path: Path,
    path: str,
    response: httpx.Response,
    kind: ErrorKind,
    wait: timedelta | None,
) -> None:
    fake.override[path] = response
    with pytest.raises(PlatformError) as error:
        platform.publish(tt_request(tmp_path), None, lambda _: None)
    assert error.value.kind is kind
    if wait is not None:
        assert error.value.retry_after == NOW + wait


def test_rate_limit_prefers_retry_after(platform: TikTokPlatform, fake: FakeTikTok, tmp_path: Path) -> None:
    response = err(429, "rate_limit_exceeded")
    response.headers["Retry-After"] = "5"
    fake.override[INIT] = response
    with pytest.raises(PlatformError) as error:
        platform.publish(tt_request(tmp_path), None, lambda _: None)
    assert error.value.retry_after == NOW + timedelta(seconds=5)


def test_a_server_error_on_init_is_uncertain_and_not_retried(
    platform: TikTokPlatform, fake: FakeTikTok, tmp_path: Path
) -> None:
    fake.override[INIT] = httpx.Response(502)
    saved: list[Checkpoint] = []
    with pytest.raises(PlatformError) as error:
        platform.publish(tt_request(tmp_path), None, saved.append)
    assert error.value.kind is ErrorKind.UNCERTAIN
    assert fake.paths().count(INIT) == 1 and saved == []


def test_a_chunk_server_error_is_retried(platform: TikTokPlatform, fake: FakeTikTok, tmp_path: Path) -> None:
    replies = iter([httpx.Response(500), httpx.Response(201)])
    inner = fake.__call__

    def handler(req: httpx.Request) -> httpx.Response:
        return next(replies) if req.method == "PUT" else inner(req)

    platform.api.http = httpx.Client(transport=httpx.MockTransport(handler))
    assert isinstance(platform.publish(tt_request(tmp_path), None, lambda _: None), Published)


CHECKPOINT: Checkpoint = {"publish_id": "v_pub_file~1"}


def test_reconcile_found(platform: TikTokPlatform, tmp_path: Path) -> None:
    assert platform.reconcile(tt_request(tmp_path), CHECKPOINT) == Found("7")


def test_reconcile_not_found_when_failed_or_unknown(platform: TikTokPlatform, fake: FakeTikTok, tmp_path: Path) -> None:
    fake.statuses = [{"status": "FAILED", "fail_reason": "internal"}]
    assert platform.reconcile(tt_request(tmp_path), CHECKPOINT) == NotFound()
    fake.override["/v2/post/publish/status/fetch/"] = err(400, "invalid_publish_id")
    assert platform.reconcile(tt_request(tmp_path), CHECKPOINT) == NotFound()


def test_reconcile_cannot_tell(platform: TikTokPlatform, fake: FakeTikTok, tmp_path: Path) -> None:
    assert isinstance(platform.reconcile(tt_request(tmp_path), None), CannotTell)
    fake.statuses = [{"status": "PROCESSING_UPLOAD"}]
    assert isinstance(platform.reconcile(tt_request(tmp_path), CHECKPOINT), CannotTell)
    assert all(r.method == "POST" for r in fake.requests)  # never uploads


def test_readback(platform: TikTokPlatform, fake: FakeTikTok) -> None:
    post = platform.readback("7")
    assert (post.remote_id, post.url, post.text, post.duration_s) == ("7", "https://tiktok.com/v/7", "A caption", 30.0)
    req = fake.requests[0]
    assert req.url.params["fields"] == tiktok.VIDEO_FIELDS
    assert body(req) == {"filters": {"video_ids": ["7"]}}


def test_readback_of_a_private_post_returns_nothing_to_compare(platform: TikTokPlatform, fake: FakeTikTok) -> None:
    post = platform.readback("v_pub_file~1")
    assert post.text is None and fake.requests == []


def test_list_own_pages_through_the_cursor(platform: TikTokPlatform, fake: FakeTikTok) -> None:
    assert [p.remote_id for p in platform.list_own("acct-1")] == ["9", "2"]
    assert [body(r) for r in fake.requests] == [{"max_count": 20}, {"max_count": 20, "cursor": 123}]


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"file": Path("clip.avi")}, "file"),
        ({"media": media(fps=15.0)}, "file"),
        ({"media": media(width=200)}, "file"),
        ({"draft": Draft(version=1, text="😀" * 1500)}, "text"),
        ({"options": {"is_aigc": "yes"}}, "is_aigc"),
        ({"options": {"video_cover_timestamp_ms": "soon"}}, "options"),
    ],
)
def test_validate(platform: TikTokPlatform, changes: dict[str, Any], field: str) -> None:
    assert [p.field for p in platform.validate(request(**changes))] == [field]


def test_validate_accepts_a_good_request(platform: TikTokPlatform) -> None:
    assert platform.validate(request(options={"disable_comment": "true"})) == []


def test_sentinel_token_only_in_the_header_and_never_in_a_reason(tmp_path: Path) -> None:
    reasons: list[str] = []
    paths = (CREATOR, INIT, "/video/", "/v2/post/publish/status/fetch/")
    for path in paths:
        for response in (err(400, "invalid_param"), err(401, "access_token_invalid"), httpx.Response(500)):
            fake = FakeTikTok()
            fake.override[path] = response
            http = httpx.Client(transport=httpx.MockTransport(fake))
            platform = TikTokPlatform(
                http, Tokens(TOKEN, ("tiktok", "acct-1")), "acct-1", now=lambda: NOW, sleep=lambda s: None
            )
            with pytest.raises(PlatformError) as error:
                platform.publish(tt_request(tmp_path), None, lambda _: None)
            reasons.append(error.value.reason)
            reasons.append(str(error.value))
            for req in fake.requests:
                assert TOKEN not in str(req.url) and TOKEN.encode() not in req.content
                auth = req.headers.get("Authorization")
                assert auth == (None if req.method == "PUT" else f"Bearer {TOKEN}")
    assert len(reasons) == 2 * 3 * len(paths)
    assert not any("SENTINEL" in reason for reason in reasons)


def test_the_private_account_refusal_says_what_to_do_in_plain_words() -> None:
    """TikTok's words stay in the reason, for an agent; the person gets one plain next step, with no code and no
    web address."""
    error = tiktok.classify(err(403, "unaudited_client_can_only_post_to_private_accounts"), NOW)
    assert error is not None and error.kind is ErrorKind.INVALID
    assert "unaudited_client_can_only_post_to_private_accounts" in error.reason and "inbox=true" in error.reason
    assert "inbox" not in error.advice  # the agent offers the draft; the person is told one thing
    assert "Settings and privacy > Privacy > Private account" in error.advice and "try again" in error.advice


def test_advice_quotes_no_code_and_no_address() -> None:
    for code, advice in tiktok.ADVICE.items():
        assert code not in advice and "http" not in advice and "HTTP" not in advice and "_" not in advice
        assert advice.endswith(".") and advice[0].isupper()


def test_a_refusal_with_no_advice_leaves_it_empty() -> None:
    error = tiktok.classify(err(400, "invalid_param"), NOW)
    assert error is not None and error.advice == ""


@pytest.mark.parametrize(
    ("privacy", "options", "stopped"),
    [
        (["PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "SELF_ONLY"], {}, True),
        (["FOLLOWER_OF_CREATOR", "MUTUAL_FOLLOW_FRIENDS", "SELF_ONLY"], {}, False),
        (["PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "SELF_ONLY"], {"inbox": "true"}, False),
        (["PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "SELF_ONLY"], {"audited_app": "true"}, False),
        ([], {}, False),  # TikTok said nothing: nothing is claimed
    ],
)
def test_a_public_account_is_caught_before_approval(
    platform: TikTokPlatform,
    fake: FakeTikTok,
    tmp_path: Path,
    privacy: list[str],
    options: dict[str, str],
    stopped: bool,
) -> None:
    """Live on Dec 12 2026: a public account was offered PUBLIC_TO_EVERYONE, MUTUAL_FOLLOW_FRIENDS and SELF_ONLY,
    and TikTok refused even the private post after the approval. A private account gets FOLLOWER_OF_CREATOR."""
    fake.privacy = privacy
    found = platform.account_problems(tt_request(tmp_path, options=options))
    assert bool(found) is stopped
    if stopped:
        (problem,) = found
        assert problem.field == "account" and "inbox=true" in problem.message and "Private account" in problem.message
    if options.get("inbox") or options.get("audited_app"):
        assert fake.requests == []  # nothing to ask TikTok


def test_the_name_and_the_account_check_ask_tiktok_once(
    platform: TikTokPlatform, fake: FakeTikTok, tmp_path: Path
) -> None:
    """creator_info is rate-limited: a review asks it once. A post still asks afresh."""
    platform.account_name()
    platform.account_problems(tt_request(tmp_path))
    assert fake.paths() == [CREATOR]
    platform.publish(tt_request(tmp_path), None, lambda _: None)
    assert fake.paths().count(CREATOR) == 2


def test_an_account_check_that_fails_claims_nothing(platform: TikTokPlatform, fake: FakeTikTok, tmp_path: Path) -> None:
    fake.override[CREATOR] = err(401, "access_token_invalid")
    assert platform.account_problems(tt_request(tmp_path)) == []


def test_words_that_reach_a_chat_name_no_terminal_command(platform: TikTokPlatform) -> None:
    """Advice and notes are shown in the chat and on the approval card, to a person who may have no terminal."""
    for words in (*tiktok.ADVICE.values(), *platform.capabilities.notes):
        assert "videochain" not in words and "`" not in words
    assert any("goes out when you publish it again after its time" in note for note in platform.capabilities.notes)


def test_a_public_post_is_stopped_before_anyone_approves_it(platform: TikTokPlatform, tmp_path: Path) -> None:
    """TikTok refuses it only after the approval: an app it has not audited posts privately."""
    public = tt_request(tmp_path, visibility=Visibility.PUBLIC)
    assert [p.field for p in platform.validate(public)] == ["visibility"]
    assert platform.validate(tt_request(tmp_path, visibility=Visibility.PUBLIC, options={"audited_app": "true"})) == []
    assert platform.validate(tt_request(tmp_path, visibility=Visibility.PRIVATE)) == []


def test_the_review_says_what_people_can_do_with_the_post(platform: TikTokPlatform, tmp_path: Path) -> None:
    usual = platform.declares(tt_request(tmp_path))
    assert usual[0].startswith("Comments, duets and stitches are on")
    some = platform.declares(tt_request(tmp_path, options={"disable_duet": "true", "is_aigc": "true"}))
    assert some[0].startswith("Comments and stitches are on") and some[1] == "Duets are off"
    assert some[2] == "Has the AI-made label"


def test_a_draft_goes_to_the_inbox_with_the_file_alone(
    platform: TikTokPlatform, fake: FakeTikTok, tmp_path: Path
) -> None:
    """The inbox init takes no post_info: TikTok sets the caption and privacy in its app."""
    fake.statuses = [{"status": "PROCESSING_UPLOAD"}, {"status": "SEND_TO_USER_INBOX"}]
    draft = tt_request(tmp_path, visibility=Visibility.PUBLIC, options={"inbox": "true"})
    assert platform.validate(draft) == []
    saved: list[Checkpoint] = []
    assert platform.publish(draft, None, saved.append) == Processing("processing_upload")
    assert fake.paths()[:3] == ["/v2/post/publish/creator_info/query/", "/v2/post/publish/inbox/video/init/", "/video/"]
    assert body(fake.requests[1]) == {
        "source_info": {"source": "FILE_UPLOAD", "video_size": 1000, "chunk_size": 1000, "total_chunk_count": 1}
    }
    assert platform.publish(draft, saved[-1], saved.append) == Published("v_pub_file~1", None)
    assert platform.reconcile(draft, saved[-1]) == Found("v_pub_file~1")
    assert "draft" in platform.declares(draft)[0]


def test_a_draft_names_the_settings_the_app_must_be_given(platform: TikTokPlatform, tmp_path: Path) -> None:
    """The inbox takes no settings: a label the person asked for is not dropped without a word."""
    options = {"inbox": "true", "is_aigc": "true", "disable_duet": "false", "disable_comment": "true"}
    said = platform.declares(tt_request(tmp_path, options=options))
    assert said[-1] == "Set these in the TikTok app yourself: the AI-generated label and comments off"
    assert len(platform.declares(tt_request(tmp_path, options={"inbox": "true"}))) == 1


def test_a_refusal_carries_its_advice_whatever_its_kind(
    fake: FakeTikTok, platform: TikTokPlatform, tmp_path: Path
) -> None:
    fake.override[INIT] = err(403, "spam_risk_too_many_pending_share")
    with pytest.raises(PlatformError) as caught:
        platform.publish(tt_request(tmp_path), None, lambda _: None)
    assert caught.value.kind is ErrorKind.LIMIT and "Post or delete some there" in caught.value.advice


def test_a_public_post_names_the_draft_as_the_way_out(platform: TikTokPlatform, tmp_path: Path) -> None:
    (problem,) = platform.validate(tt_request(tmp_path, visibility=Visibility.PUBLIC))
    assert "inbox=true" in problem.message


def test_the_commercial_disclosure_is_always_sent(platform: TikTokPlatform, fake: FakeTikTok, tmp_path: Path) -> None:
    """The direct post reference marks brand_content_toggle as required: it goes out false unless the person
    says the video is commercial."""
    options = {"brand_organic_toggle": "true", "audited_app": "true"}
    platform.publish(tt_request(tmp_path, visibility=Visibility.PUBLIC, options=options), None, lambda _: None)
    info = body(fake.requests[1])["post_info"]
    assert (info["brand_organic_toggle"], info["brand_content_toggle"]) == (True, False)


def test_a_paid_partnership_cannot_be_private(platform: TikTokPlatform, tmp_path: Path) -> None:
    """TikTok's guidelines: branded content is never "only me". An app it has not audited posts only privately,
    so the draft is the way out, marked in the app."""
    branded = {"brand_content_toggle": "true"}
    (problem,) = platform.validate(tt_request(tmp_path, visibility=Visibility.PRIVATE, options=branded))
    assert problem.field == "visibility" and "inbox=true" in problem.message
    public = {**branded, "audited_app": "true"}
    assert platform.validate(tt_request(tmp_path, visibility=Visibility.PUBLIC, options=public)) == []
    draft = {**branded, "inbox": "true"}
    assert platform.validate(tt_request(tmp_path, visibility=Visibility.PRIVATE, options=draft)) == []
    own = {"brand_organic_toggle": "true"}  # promoting your own business may stay private
    assert platform.validate(tt_request(tmp_path, visibility=Visibility.PRIVATE, options=own)) == []
    bad = tt_request(tmp_path, options={"brand_content_toggle": "y"})
    assert [p.field for p in platform.validate(bad)] == ["brand_content_toggle"]


@pytest.mark.parametrize(
    ("options", "label", "policy"),
    [
        ({}, "No commercial content label", False),
        ({"brand_organic_toggle": "true"}, "TikTok labels it 'Promotional content'", False),
        ({"brand_content_toggle": "true"}, "TikTok labels it 'Paid partnership'", True),
        ({"brand_organic_toggle": "true", "brand_content_toggle": "true"}, "'Paid partnership'", True),
    ],
)
def test_the_review_shows_the_label_and_the_consent_line(
    platform: TikTokPlatform, tmp_path: Path, options: dict[str, str], label: str, policy: bool
) -> None:
    """What TikTok's content sharing guidelines put before the button, in their words, with their links."""
    said = platform.declares(tt_request(tmp_path, options=options))
    assert label in said[-2]
    assert said[-1].startswith("By posting, you agree to TikTok's") and MUSIC_USAGE in said[-1]
    assert (BRANDED_POLICY in said[-1]) is policy


def test_a_draft_names_the_commercial_labels_the_app_must_be_given(platform: TikTokPlatform, tmp_path: Path) -> None:
    """The inbox takes no settings, and the creator agrees to TikTok's terms in the app: no consent line here."""
    options = {"inbox": "true", "brand_content_toggle": "true", "brand_organic_toggle": "false"}
    said = platform.declares(tt_request(tmp_path, options=options))
    assert said[-1] == "Set these in the TikTok app yourself: the paid partnership label"
    assert not any("By posting" in line for line in said)


def test_a_label_tiktok_prints_on_the_post_is_marked_as_one(platform: TikTokPlatform, tmp_path: Path) -> None:
    """The review makes it stand out: everyone who sees the post sees it."""
    said = platform.declares(tt_request(tmp_path, options={"brand_organic_toggle": "true", "is_aigc": "true"}))
    labels = [line for line in said if isinstance(line, Label)]
    assert labels == ["Has the AI-made label", "Promotes your own business: TikTok labels it 'Promotional content'"]
    plain = platform.declares(tt_request(tmp_path))
    assert not any(isinstance(line, Label) for line in plain)  # "No ... label" is no label
