"""YouTube, through the YouTube Data API v3 (see docs/platforms/youtube.md).

The upload is resumable: one POST opens an upload session, then the file goes up in PUT chunks to the
session URI. A session holds no video until its last byte arrives, so the session URI is the checkpoint
and resuming asks YouTube how many bytes it already has."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from ..domain.errors import ErrorKind, PlatformError, unmapped
from ..domain.models import (
    CannotTell,
    Capabilities,
    Checkpoint,
    Found,
    Limits,
    NotFound,
    Problem,
    Processing,
    Published,
    PublishRequest,
    PublishResult,
    ReconcileResult,
    RemotePost,
    ScheduleWindow,
    Visibility,
)
from ..domain.oauth import OAuthSpec
from ..domain.ports import TokenProvider
from ..domain.rules import YES_NO, not_yes_no
from ._http import BACKOFF_S, Api, bearer, json_body, named, read_range, reason_of, retry_after, video_content_type

OAUTH = OAuthSpec(
    authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
    token_url="https://oauth2.googleapis.com/token",  # noqa: S106 - a URL, not a secret
    scopes=(
        "https://www.googleapis.com/auth/youtube.upload",  # videos.insert
        "https://www.googleapis.com/auth/youtube.readonly",  # videos.list, channels.list, playlistItems.list
    ),
    pkce="S256",
    # Without prompt=consent, a second authorization returns no refresh token.
    authorize_params={"access_type": "offline", "prompt": "consent"},
)

UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
API_URL = "https://youtube.googleapis.com/youtube/v3"
WATCH_URL = "https://www.youtube.com/watch?v="
CHUNK = 8 * 1024 * 1024  # a multiple of 256 KiB, as YouTube requires
QUOTA_RESET_TZ = ZoneInfo("America/Los_Angeles")  # quotas reset at midnight Pacific
SESSION_EXPIRED = "the upload session expired"
DEFAULT_CATEGORY = "22"  # People & Blogs

_LIMIT_REASONS = {"quotaExceeded", "uploadLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded"}
_INVALID_REASONS = {"forbiddenPrivacySetting", "forbiddenLicenseSetting", "notImplemented"}
_BOOL_OPTIONS = ("made_for_kids", "synthetic_media", "paid_placement", "notify_subscribers")
_DURATION = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?")


class _SessionExpired(PlatformError):
    """The resumable session is gone (404). Whether it finished (a video exists) before the run that held it
    died is unknown, so it is uncertain: reconcile and a person decide, and no second session is started."""

    def __init__(self) -> None:
        super().__init__(ErrorKind.UNCERTAIN, SESSION_EXPIRED)


def _reasons(response: httpx.Response) -> set[str]:
    error = json_body(response).get("error")
    errors = error.get("errors") if isinstance(error, dict) else None
    if not isinstance(errors, list):
        return set()
    return {str(e["reason"]) for e in errors if isinstance(e, dict) and e.get("reason")}


def _next_pacific_midnight(now: datetime) -> datetime:
    local = now.astimezone(QUOTA_RESET_TZ)
    midnight = datetime.combine(local.date() + timedelta(days=1), datetime.min.time(), QUOTA_RESET_TZ)
    return midnight.astimezone(UTC)


def classify(response: httpx.Response, now: datetime) -> PlatformError | None:
    """YouTube's error table. None falls back to the HTTP status (5xx: transient or uncertain); success bodies
    (a video, or an empty 308 "resume incomplete") carry no `error`, so they are None too."""
    status, reasons, reason = response.status_code, _reasons(response), reason_of(response)
    if status == 404 and "/upload/" in response.request.url.path:
        return _SessionExpired()
    if "quotaExceeded" in reasons:
        return PlatformError(ErrorKind.LIMIT, reason, _next_pacific_midnight(now))
    if "uploadLimitExceeded" in reasons:  # the channel's daily upload cap
        return PlatformError(ErrorKind.LIMIT, reason, now + timedelta(hours=24))
    if reasons & _LIMIT_REASONS:
        return PlatformError(ErrorKind.LIMIT, reason, retry_after(response, now))
    if reasons & _INVALID_REASONS or status == 501:
        return PlatformError(ErrorKind.INVALID, reason)
    if status == 403 and "forbidden" in reasons:  # not authorized, or uploads paused for the channel
        return PlatformError(ErrorKind.AUTH, reason)
    if status == 409:  # conflict
        return PlatformError(ErrorKind.TRANSIENT, reason)
    return None


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _seconds(duration: str) -> float | None:
    """An ISO 8601 duration as YouTube writes it (PT1H2M3S, P1DT2S, P0D) in seconds."""
    match = _DURATION.fullmatch(duration)
    if not match or duration in ("P", "PT"):
        return None
    days, hours, minutes, seconds = (float(g) if g else 0.0 for g in match.groups())
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def _post(video: dict[str, Any]) -> RemotePost:
    snippet, status = video.get("snippet", {}), video.get("status", {})
    duration = video.get("contentDetails", {}).get("duration")
    publish_at = status.get("publishAt")
    privacy = status.get("privacyStatus")
    return RemotePost(
        remote_id=video["id"],
        url=WATCH_URL + video["id"],
        title=snippet.get("title"),
        text=snippet.get("description"),
        visibility=Visibility(privacy) if privacy in Visibility else None,
        publish_at=datetime.fromisoformat(publish_at) if publish_at else None,
        duration_s=_seconds(duration) if duration else None,
    )


class YouTubePlatform:
    """Publishes to the person's own YouTube channel.

    Options read from `request.options` ("true"/"false" unless said otherwise):
    - `category_id`: a YouTube category id, digits only (default "22", People & Blogs).
    - `made_for_kids`: the made-for-kids self-declaration (default "false").
    - `synthetic_media`: the video contains realistic altered or synthetic media (default "false").
    - `paid_placement`: the video has paid product placement (default "false").
    - `notify_subscribers`: notify subscribers of the upload (default "true").

    Checkpoint keys: `session` (the session URI) and `total` (file bytes) after the session opens;
    `video_id` once the last byte is in."""

    name = "youtube"
    capabilities = Capabilities(
        sends=frozenset({"title", "text", "tags"}),
        visibilities=frozenset(Visibility),
        # UNVERIFIED: the docs give no maximum lead time for publishAt.
        native_schedule=ScheduleWindow(min_ahead=timedelta(minutes=1), max_ahead=timedelta(days=365)),
        readback_fields=frozenset({"title", "text", "visibility", "publish_at", "duration_s"}),
        options=frozenset({"category_id", *_BOOL_OPTIONS}),
        limits=Limits(
            max_duration_s=12 * 3600, max_bytes=256 * 1024**3, title_max=100, text_max=5000, title_required=True
        ),
        notes=(
            "Videos over 15 minutes need a phone-verified channel.",
            "Vertical or square videos up to 3 minutes become Shorts automatically.",
            "A scheduled video stays private until its time, then goes public.",
            "The API allows 100 uploads a day per developer project.",
        ),
    )

    def __init__(
        self,
        http: httpx.Client,
        tokens: TokenProvider,
        account_id: str,
        now: Callable[[], datetime],
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.tokens, self.account_id, self.now = tokens, account_id, now
        self.api = Api(http, classify, now, sleep)
        self.chunk_size = CHUNK

    def _auth(self, account_id: str | None = None) -> dict[str, str]:
        return bearer(self.tokens.access_token(self.name, account_id or self.account_id))

    # validate

    def validate(self, request: PublishRequest) -> list[Problem]:
        out: list[Problem] = []
        draft, options = request.draft, request.options
        for field, text in (("title", draft.title), ("text", draft.text)):
            if "<" in text or ">" in text:
                out.append(Problem(field, "YouTube does not allow < or >"))
        if sum(len(t) for t in draft.tags) + max(len(draft.tags) - 1, 0) > 500:
            out.append(Problem("tags", "YouTube allows 500 characters of tags in total"))
        if request.publish_at is not None and request.visibility is not Visibility.PUBLIC:
            out.append(Problem("publish_at", "a scheduled YouTube video goes public at its time: choose public"))
        if not options.get("category_id", DEFAULT_CATEGORY).isdigit():
            out.append(Problem("category_id", "must be a YouTube category id (digits)"))
        out.extend(not_yes_no(options, _BOOL_OPTIONS))
        return out

    # what the review shows

    def account_name(self) -> str:
        params = {"part": "snippet", "mine": "true"}
        data = self.api.json(
            "GET", f"{API_URL}/channels", idempotent=True, params=params, headers=self._auth(), retry=False
        )
        snippet = (data.get("items") or [{}])[0].get("snippet", {})
        return named(snippet.get("title"), snippet.get("customUrl"))

    def declares(self, request: PublishRequest) -> tuple[str, ...]:
        options = request.options
        category = options.get("category_id", DEFAULT_CATEGORY)
        return (
            "It is made for kids" if _flag(options, "made_for_kids", default=False) else "It is not made for kids",
            "It has realistic altered or AI-made content"
            if _flag(options, "synthetic_media", default=False)
            else "It has no realistic altered or AI-made content",
            "It includes a paid promotion"
            if _flag(options, "paid_placement", default=False)
            else "It has no paid promotion",
            "Your subscribers are notified"
            if _flag(options, "notify_subscribers", default=True)
            else "Your subscribers are not notified",
            "Its category is " + ("People & Blogs" if category == DEFAULT_CATEGORY else f"YouTube's number {category}"),
        )

    # publish

    def publish(
        self, request: PublishRequest, checkpoint: Checkpoint | None, save: Callable[[Checkpoint], None]
    ) -> PublishResult:
        if checkpoint and "video_id" in checkpoint:
            return self._poll(str(checkpoint["video_id"]))
        total = request.file.stat().st_size
        session = str(checkpoint["session"]) if checkpoint and "session" in checkpoint else None
        if session is None:
            session = self._open_session(request, total)
            save({"session": session, "total": total})
        video = self._upload(session, request, total)  # an expired saved session raises uncertain
        video_id = str(video["id"])
        save({"session": session, "total": total, "video_id": video_id})
        return self._poll(video_id)

    def _metadata(self, request: PublishRequest) -> dict[str, Any]:
        options, draft = request.options, request.draft
        status: dict[str, Any] = {
            "privacyStatus": request.visibility.value,
            "selfDeclaredMadeForKids": _flag(options, "made_for_kids", default=False),
            "containsSyntheticMedia": _flag(options, "synthetic_media", default=False),
        }
        if request.publish_at is not None:
            status["privacyStatus"] = Visibility.PRIVATE.value  # publishAt is accepted only on private videos
            status["publishAt"] = _iso(request.publish_at)
        return {
            "snippet": {
                "title": draft.title,
                "description": draft.text,
                "tags": list(draft.tags),
                "categoryId": options.get("category_id", DEFAULT_CATEGORY),
            },
            "status": status,
            "paidProductPlacementDetails": {"hasPaidProductPlacement": _flag(options, "paid_placement", default=False)},
        }

    def _open_session(self, request: PublishRequest, total: int) -> str:
        params = {
            "uploadType": "resumable",
            "part": "snippet,status,paidProductPlacementDetails",
            "notifySubscribers": str(_flag(request.options, "notify_subscribers", default=True)).lower(),
        }
        headers = {
            **self._auth(),
            "X-Upload-Content-Length": str(total),
            "X-Upload-Content-Type": video_content_type(request.file),
        }
        response = self.api.call(
            "POST",
            UPLOAD_URL,
            idempotent=True,  # a session without bytes is no video, so asking for another one is safe
            params=params,
            headers=headers,
            json=self._metadata(request),
        )
        location = str(response.headers.get("Location", ""))
        url = httpx.URL(location) if location else None
        if url is None or url.scheme != "https" or not url.host.endswith(".googleapis.com"):
            raise unmapped("YouTube opened an upload session without a usable session URI", body_sent=True)
        return location

    def _session_put(
        self, session: str, headers: dict[str, str], content: bytes = b"", *, retry: bool = True
    ) -> httpx.Response:
        # 308 means "resume incomplete" here, never a redirect.
        return self.api.call(
            "PUT",
            session,
            idempotent=True,
            retry=retry,
            headers={**self._auth(), **headers},
            content=content,
            follow_redirects=False,
        )

    def _offset(self, session: str, total: int) -> int | dict[str, Any]:
        """How many bytes the session holds, or the video resource when the upload is already complete."""
        response = self._session_put(session, {"Content-Range": f"bytes */{total}"})
        video = _finished(response)
        return _received(response) if video is None else video

    def _upload(self, session: str, request: PublishRequest, total: int) -> dict[str, Any]:
        state = self._offset(session, total)
        if isinstance(state, dict):
            return state
        offset, content_type = state, video_content_type(request.file)
        waits = iter(BACKOFF_S)
        while True:
            chunk = read_range(request.file, offset, self.chunk_size)  # one chunk at a time, never the whole file
            end = offset + len(chunk) - 1
            headers = {"Content-Type": content_type, "Content-Range": f"bytes {offset}-{end}/{total}"}
            try:
                response = self._session_put(session, headers, chunk, retry=False)
            except PlatformError as err:
                wait = next(waits, None)
                if err.kind is not ErrorKind.TRANSIENT or wait is None:
                    raise
                self.api.sleep(wait)
                state = self._offset(session, total)  # the chunk may have arrived: never send it again blindly
                if isinstance(state, dict):
                    return state
                offset = state
                continue
            if (video := _finished(response)) is not None:
                return video
            received = _received(response)
            if received <= offset:  # no progress: stop rather than loop
                raise PlatformError(ErrorKind.TRANSIENT, "YouTube accepted no bytes of the last chunk")
            offset, waits = received, iter(BACKOFF_S)

    def _video(self, video_id: str, parts: str) -> dict[str, Any] | None:
        data = self.api.json(
            "GET", f"{API_URL}/videos", idempotent=True, params={"id": video_id, "part": parts}, headers=self._auth()
        )
        items = data.get("items") or []
        return items[0] if items else None

    def _poll(self, video_id: str) -> PublishResult:
        video = self._video(video_id, "status,processingDetails")
        if video is None:
            return Processing("uploaded; YouTube does not list the video yet")  # UNVERIFIED: listing lag
        status, processing = video.get("status", {}), video.get("processingDetails", {})
        upload_status = status.get("uploadStatus")
        if upload_status == "processed":  # first: processingStatus "terminated" only means its details are gone
            return Published(video_id, WATCH_URL + video_id)
        if upload_status in ("failed", "rejected", "deleted") or processing.get("processingStatus") == "failed":
            why = (
                status.get("rejectionReason")
                or status.get("failureReason")
                or processing.get("processingFailureReason")
            )
            raise PlatformError(ErrorKind.INVALID, f"YouTube did not accept the video: {upload_status} ({why})")
        if processing.get("processingStatus") == "succeeded":
            return Published(video_id, WATCH_URL + video_id)
        return Processing(f"YouTube is processing the video ({upload_status or 'uploaded'})")

    # reconcile, readback, catalog

    def reconcile(self, request: PublishRequest, checkpoint: Checkpoint | None) -> ReconcileResult:
        if not checkpoint:
            return NotFound()  # at most a session was opened, and a session without bytes is no video
        if "video_id" in checkpoint:
            video_id = str(checkpoint["video_id"])
            return Found(video_id, WATCH_URL + video_id) if self._video(video_id, "id") else NotFound()
        try:
            state = self._offset(str(checkpoint["session"]), int(checkpoint["total"]))
        except _SessionExpired:
            return CannotTell(f"{SESSION_EXPIRED}; check the channel's uploads before publishing again")
        if isinstance(state, dict):
            return Found(str(state["id"]), WATCH_URL + str(state["id"]))
        return NotFound()  # the upload is incomplete, so no video exists

    def readback(self, remote_id: str) -> RemotePost:
        video = self._video(remote_id, "snippet,status,contentDetails")
        if video is None:
            raise PlatformError(ErrorKind.INVALID, f"YouTube has no video {remote_id}")
        return _post(video)

    def list_own(self, account_id: str) -> Iterator[RemotePost]:
        """The channel's uploads playlist, newest first, with details from videos.list (50 per call)."""
        params = {"part": "contentDetails", "mine": "true"}
        channels = self.api.json(
            "GET", f"{API_URL}/channels", idempotent=True, params=params, headers=self._auth(account_id)
        )
        items = channels.get("items") or []
        if not items:
            return
        playlist = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        page_token: str | None = None
        while True:
            params = {"part": "contentDetails", "playlistId": playlist, "maxResults": "50"}
            if page_token:
                params["pageToken"] = page_token
            page = self.api.json(
                "GET", f"{API_URL}/playlistItems", idempotent=True, params=params, headers=self._auth(account_id)
            )
            ids = [item["contentDetails"]["videoId"] for item in page.get("items") or []]
            if ids:
                videos = self.api.json(
                    "GET",
                    f"{API_URL}/videos",
                    idempotent=True,
                    params={"id": ",".join(ids), "part": "snippet,status,contentDetails"},
                    headers=self._auth(account_id),
                )
                by_id = {v["id"]: v for v in videos.get("items") or []}
                yield from (_post(by_id[i]) for i in ids if i in by_id)  # deleted videos drop out
            page_token = page.get("nextPageToken")
            if not page_token:
                return


def _flag(options: Mapping[str, str], key: str, *, default: bool) -> bool:
    return YES_NO.get(options.get(key, ""), default)


def _finished(response: httpx.Response) -> dict[str, Any] | None:
    """The video resource once the upload is complete (any answer but 308 "resume incomplete"), else None."""
    if response.status_code == 308:
        return None
    video: dict[str, Any] = response.json()
    return video


def _received(response: httpx.Response) -> int:
    """The next byte to send after a 308: `Range: bytes=0-N` means N+1; no Range means 0."""
    match = re.fullmatch(r"bytes=0-(\d+)", response.headers.get("Range", ""))
    return int(match.group(1)) + 1 if match else 0
