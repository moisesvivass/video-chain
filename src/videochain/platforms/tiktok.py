"""TikTok, through the Content Posting API: Direct Post, or a draft sent to the creator's TikTok inbox. Both upload
the file in chunks.

Facts and sources: docs/platforms/tiktok.md. Every response carries an `error` object whose `code` is "ok" on
success; some refusals (spam risk, active-user cap) come back with HTTP 200, so the classifier reads it on every
response."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx

from ..domain.errors import ErrorKind, PlatformError
from ..domain.models import (
    CannotTell,
    Capabilities,
    Checkpoint,
    Found,
    Label,
    Limits,
    NotFound,
    Problem,
    Processing,
    Published,
    PublishRequest,
    PublishResult,
    ReconcileResult,
    RemotePost,
    Visibility,
)
from ..domain.oauth import OAuthSpec
from ..domain.ports import TokenProvider
from ..domain.rules import not_yes_no
from ._http import (
    Api,
    Unmapped,
    ai_label,
    bearer,
    cover,
    json_body,
    named,
    read_range,
    reason_of,
    retry_after,
    video_content_type,
)

OAUTH = OAuthSpec(
    authorize_url="https://www.tiktok.com/v2/auth/authorize/",
    token_url="https://open.tiktokapis.com/v2/oauth/token/",  # noqa: S106 (a URL, not a secret)
    scopes=("video.publish", "video.upload", "video.list"),
    pkce="hex",
    client_id_param="client_key",
    scope_separator=",",
)

API = "https://open.tiktokapis.com/v2"
CREATOR_INFO = f"{API}/post/publish/creator_info/query/"
INIT = f"{API}/post/publish/video/init/"
INBOX_INIT = f"{API}/post/publish/inbox/video/init/"
STATUS = f"{API}/post/publish/status/fetch/"
VIDEO_QUERY = f"{API}/video/query/"
VIDEO_LIST = f"{API}/video/list/"
VIDEO_FIELDS = "id,share_url,title,video_description,duration,create_time"

MIB = 1024 * 1024
CHUNK = 10 * MIB  # inside TikTok's 5-64 MB window; the last chunk takes the remainder (under 20 MB)
CAPTION_MAX = 2200  # UTF-16 code units
READBACK_TEXT_MAX = 150  # read-back title/description are cut at 150 characters
LIST_PAGE = 20

PRIVACY = {Visibility.PUBLIC: "PUBLIC_TO_EVERYONE", Visibility.PRIVATE: "SELF_ONLY"}
VIDEO_SUFFIXES = (".mp4", ".mov", ".webm")
BOOL_OPTIONS = ("disable_comment", "disable_duet", "disable_stitch", "is_aigc")
OWN_BRAND = "brand_organic_toggle"  # promotes the creator's own business: labelled "Promotional content"
BRANDED = "brand_content_toggle"  # a paid partnership with a third party: labelled "Paid partnership"
COMMERCIAL = (OWN_BRAND, BRANDED)  # always sent, false unless the person says otherwise (the reference requires one)
MUSIC_USAGE = "https://www.tiktok.com/legal/page/global/music-usage-confirmation/en"
BRANDED_POLICY = "https://www.tiktok.com/legal/page/global/bc-policy/en"
COVER_OPTION = "video_cover_timestamp_ms"
AUDITED_OPTION = "audited_app"  # read here only, never sent
INBOX_OPTION = "inbox"  # read here only: send a draft to the TikTok app instead of posting
DRAFT_UNSENT = (  # settings the inbox takes none of, by what the person sets in the app
    ("is_aigc", "the AI-generated label"),
    ("disable_comment", "comments off"),
    ("disable_duet", "duets off"),
    ("disable_stitch", "stitches off"),
    (COVER_OPTION, "the cover frame"),
    (OWN_BRAND, "the promotional content label"),
    (BRANDED, "the paid partnership label"),
)
INTERACTIONS = (("comments", "disable_comment"), ("duets", "disable_duet"), ("stitches", "disable_stitch"))
CREATOR_SETTINGS = (
    ("comment_disabled", "disable_comment"),
    ("duet_disabled", "disable_duet"),
    ("stitch_disabled", "disable_stitch"),
)
PROCESSING = ("PROCESSING_UPLOAD", "PROCESSING_DOWNLOAD", "SEND_TO_USER_INBOX")
COMPLETE = "PUBLISH_COMPLETE"
IN_INBOX = "SEND_TO_USER_INBOX"  # the end for a draft: the creator posts it from the app

RATE_LIMIT_WAIT = timedelta(seconds=60)
REVIEW_FRESH = timedelta(seconds=30)  # one creator_info serves a review's name and account check; never a post
DAILY_WAIT = timedelta(hours=24)
DAILY_LIMITS = frozenset({"spam_risk_too_many_posts", "spam_risk_too_many_pending_share", "reached_active_user_cap"})
AUTH_CODES = frozenset({"access_token_invalid", "scope_not_authorized", "scope_permission_missed"})
INVALID_CODES = frozenset(
    {
        "unaudited_client_can_only_post_to_private_accounts",
        "privacy_level_option_mismatch",
        "url_ownership_unverified",
        "invalid_param",
        "invalid_params",
        "invalid_file_upload",
        "invalid_publish_id",
        "token_not_authorized_for_specified_publish_id",
        "spam_risk_user_banned_from_posting",
        "spam_risk_text",
        "spam_risk",
    }
)

MAKE_PRIVATE = "in the TikTok app, Settings and privacy > Privacy > Private account"
PUBLIC_ONLY = "PUBLIC_TO_EVERYONE"  # offered only to a public account
FOLLOWERS = "FOLLOWER_OF_CREATOR"  # offered only to a private account

# What the person can do about a refusal, in plain words: TikTok's own stay in the reason, for an agent
ADVICE = {
    "unaudited_client_can_only_post_to_private_accounts": "Your TikTok account is public, and this app can post "
    f"only to a private one. Make it private ({MAKE_PRIVATE}), then ask in the chat to try again.",
    "spam_risk_too_many_pending_share": "Your TikTok app already holds 5 drafts waiting to be posted, the most TikTok "
    "allows. Post or delete some there.",
    "scope_not_authorized": "Your TikTok connection is missing the permission for drafts. Ask in the chat to set it "
    "up again.",
}
# What an agent can do besides, added to TikTok's own words in the reason (the person sees it only under Details)
FOR_AGENTS = {
    "unaudited_client_can_only_post_to_private_accounts": f"Or send it as a draft ({INBOX_OPTION}=true): the account "
    "can stay public, and the person posts it from the TikTok app.",
    "scope_not_authorized": "Drafts need the video.upload scope: add it to the TikTok developer app if it is missing, "
    "then connect TikTok again.",
}


def _error_code(response: httpx.Response) -> str | None:
    error = json_body(response).get("error")
    code = error.get("code") if isinstance(error, dict) else None
    return str(code) if code else None


def classify(response: httpx.Response, now: datetime) -> PlatformError | None:
    """TikTok's error table, by `error.code`. "ok" (or no code) is a success; on an error status, any other code
    falls back to the HTTP status (internal_error included); on HTTP 200 it is a refusal no row maps."""
    code, reason = _error_code(response), reason_of(response)
    advice, extra = ADVICE.get(code or "", ""), FOR_AGENTS.get(code or "")
    reason = f"{reason}. {extra}" if extra else reason
    if code == "rate_limit_exceeded":
        return PlatformError(ErrorKind.LIMIT, reason, retry_after(response, now) or now + RATE_LIMIT_WAIT)
    if code in DAILY_LIMITS:
        return PlatformError(ErrorKind.LIMIT, reason, now + DAILY_WAIT, advice=advice)
    if code in AUTH_CODES:
        return PlatformError(ErrorKind.AUTH, reason, advice=advice)
    if code in INVALID_CODES:
        return PlatformError(ErrorKind.INVALID, reason, advice=advice)
    if response.status_code < 400 and (code or "ok") != "ok":
        return Unmapped(reason)
    return None


def _chunks(size: int) -> tuple[int, int]:
    """(chunk_size, chunk_count): CHUNK-sized chunks with a larger last one. Under two of them the file goes whole:
    TikTok refuses a single chunk whose size is not the file's (seen live on Dec 16 2026 with 14 MB)."""
    if size < 2 * CHUNK:
        return size, 1
    return CHUNK, size // CHUNK


def _and(words: list[str]) -> str:
    return " and ".join(filter(None, (", ".join(words[:-1]), words[-1])))


def _utf16_len(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


@dataclass(frozen=True)
class _Status:
    """What one status response says. `post_id` is set once the post exists for good: its public video id
    (`public`), or the publish_id of a private post, which never gets one. None while TikTok is still working
    or a public post waits for moderation to give its id."""

    status: str
    fail_reason: str
    post_id: str | None
    public: bool

    @classmethod
    def parse(cls, data: Mapping[str, Any], request: PublishRequest, publish_id: str) -> _Status:
        status, fail_reason = str(data.get("status", "")), str(data.get("fail_reason", "unknown"))
        if status == IN_INBOX and inbox(request):
            return cls(status, fail_reason, publish_id, False)
        if status != COMPLETE:
            return cls(status, fail_reason, None, False)
        ids = data.get("publicaly_available_post_id") or []  # sic: TikTok's spelling
        if ids:
            return cls(status, fail_reason, str(ids[0]), True)
        if request.visibility is Visibility.PUBLIC:
            return cls(status, fail_reason, None, False)
        return cls(status, fail_reason, publish_id, False)


def _commercial(options: Mapping[str, str]) -> tuple[str, str]:
    """The commercial content disclosure and the consent line TikTok's content sharing guidelines put before the
    button, in their words: approving the post is posting it."""
    branded, own = options.get(BRANDED) == "true", options.get(OWN_BRAND) == "true"
    music = f"Music Usage Confirmation ({MUSIC_USAGE})"
    if branded:  # with both on, TikTok shows the paid partnership label alone
        return (
            Label("A paid partnership: TikTok labels it 'Paid partnership'"),
            f"By posting, you agree to TikTok's Branded Content Policy ({BRANDED_POLICY}) and {music}",
        )
    agree = f"By posting, you agree to TikTok's {music}"
    if own:
        return Label("Promotes your own business: TikTok labels it 'Promotional content'"), agree
    return "No commercial content label ('Promotional content' or 'Paid partnership')", agree


def inbox(request: PublishRequest) -> bool:
    """Whether this post goes to the creator's TikTok inbox as a draft instead of out."""
    return request.options.get(INBOX_OPTION) == "true"


class TikTokPlatform:
    """Direct Post to TikTok, or a draft in the creator's TikTok inbox.

    Option keys read from `request.options`: `disable_comment`, `disable_duet`, `disable_stitch`, `is_aigc`,
    `brand_organic_toggle`, `brand_content_toggle`, `audited_app` and `inbox` ("true" or "false"), and
    `video_cover_timestamp_ms` (an integer). The caption is the draft text; TikTok has no separate title. A draft
    carries the video only: TikTok's inbox takes no caption and no settings, so the creator adds them in the app.
    Checkpoint keys: `publish_id`, `upload_url`, `next_chunk`, `username`; the chunks are recomputed from the
    file's size."""

    name = "tiktok"
    capabilities = Capabilities(
        visibilities=frozenset(PRIVACY),
        native_schedule=None,
        readback_fields=frozenset({"text", "duration_s"}),
        options=frozenset({*BOOL_OPTIONS, *COMMERCIAL, COVER_OPTION, AUDITED_OPTION, INBOX_OPTION}),
        limits=Limits(max_duration_s=600, max_bytes=4 * 1024 * MIB, text_max=CAPTION_MAX),
        notes=(
            "Until TikTok audits your app, every post is private (SELF_ONLY) and the account must be set to "
            "private when posting. A draft sent to your TikTok app has neither limit: you post it from there.",
            "TikTok cannot schedule through its API: a scheduled post goes out when you publish it again after "
            "its time.",
            "The creator's own settings can cap the duration at 3, 5 or 10 minutes; it is checked before upload.",
            "Private posts get no public video id, so verify cannot read them back.",
            "About 15 posts a day per account, shared by every app.",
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
        self._reviewed: tuple[datetime, dict[str, Any]] | None = None

    def _post(self, url: str, *, idempotent: bool, account_id: str | None = None, **kwargs: Any) -> dict[str, Any]:
        """A JSON call with the bearer token; returns `data`."""
        token = self.tokens.access_token(self.name, account_id or self.account_id)
        headers = {**bearer(token), "Content-Type": "application/json; charset=UTF-8"}
        data: dict[str, Any] = (
            self.api.json("POST", url, idempotent=idempotent, headers=headers, **kwargs).get("data") or {}
        )
        return data

    # --- Platform ---

    def validate(self, request: PublishRequest) -> list[Problem]:
        out: list[Problem] = []
        media = request.media
        if request.file.suffix.lower() not in VIDEO_SUFFIXES:
            out.append(Problem("file", f"TikTok takes MP4, MOV or WebM, not {request.file.suffix or 'no extension'}"))
        if media.fps and not 23 <= media.fps <= 60:
            out.append(Problem("file", f"{media.fps:g} fps; TikTok needs 23 to 60 fps"))
        if not (360 <= media.width <= 4096 and 360 <= media.height <= 4096):
            out.append(Problem("file", f"{media.width}x{media.height}; each side must be 360 to 4096 px"))
        if len(request.draft.text) <= CAPTION_MAX < _utf16_len(request.draft.text):
            out.append(Problem("text", f"the caption is over {CAPTION_MAX} UTF-16 units (emoji count twice)"))
        options = request.options
        if request.visibility is Visibility.PUBLIC and options.get(AUDITED_OPTION) != "true" and not inbox(request):
            out.append(
                Problem(
                    "visibility",
                    "TikTok lets an app it has not audited post only privately, and a personal app is never audited: "
                    f"choose private, or send it as a draft you post from the TikTok app ({INBOX_OPTION}=true)",
                )
            )
        if options.get(BRANDED) == "true" and request.visibility is Visibility.PRIVATE and not inbox(request):
            out.append(
                Problem(
                    "visibility",
                    "TikTok does not let a paid partnership (brand_content_toggle) be private: make it public if "
                    f"TikTok audited your app, or send it as a draft ({INBOX_OPTION}=true) and mark the paid "
                    "partnership in the TikTok app",
                )
            )
        out.extend(not_yes_no(options, (*BOOL_OPTIONS, *COMMERCIAL, AUDITED_OPTION, INBOX_OPTION)))
        if COVER_OPTION in options and not options[COVER_OPTION].isdigit():
            out.append(Problem("options", f"{COVER_OPTION} must be a whole number of milliseconds"))
        return out

    def _creator_for_review(self) -> dict[str, Any]:
        """creator_info for what the person is shown, asked once for the name and the account check together
        (TikTok rate-limits it). A post always asks afresh, as TikTok requires."""
        now = self.now()
        if self._reviewed is None or now - self._reviewed[0] > REVIEW_FRESH:
            self._reviewed = (now, self._post(CREATOR_INFO, idempotent=True, retry=False))
        return self._reviewed[1]

    def account_name(self) -> str:
        creator = self._creator_for_review()
        return named(creator.get("creator_nickname"), creator.get("creator_username"))

    def account_problems(self, request: PublishRequest) -> list[Problem]:
        """Until TikTok audits the app, a direct post works only from a private account, and TikTok says which
        the account is only through the levels it offers: a public one gets PUBLIC_TO_EVERYONE, a private one
        FOLLOWER_OF_CREATOR. Asked before approval, so the person is not told after pressing Post now. A draft
        goes to the app whatever the account, and a creator_info that fails says nothing here: the account name
        reports a sign-in that is over."""
        if inbox(request) or request.options.get(AUDITED_OPTION) == "true":
            return []
        try:
            offered = self._creator_for_review().get("privacy_level_options") or []
        except PlatformError:
            return []
        if PUBLIC_ONLY not in offered or FOLLOWERS in offered:
            return []
        return [
            Problem(
                "account",
                "the TikTok account is public, and TikTok lets this app post only to a private account. Send it to "
                f"the TikTok app as a draft ({INBOX_OPTION}=true), or the person makes the account private "
                f"({MAKE_PRIVATE}) and asks again",
            )
        ]

    def declares(self, request: PublishRequest) -> tuple[str, ...]:
        if inbox(request):
            said = (
                "It goes to your TikTok app as a draft, with the video only. Nothing is posted until you finish it "
                "there: you paste the text and choose who sees it",
            )
            unsent = [what for key, what in DRAFT_UNSENT if request.options.get(key, "false") not in ("", "false")]
            return (*said, f"Set these in the TikTok app yourself: {_and(unsent)}") if unsent else said
        options = request.options
        off = [what for what, key in INTERACTIONS if options.get(key) == "true"]
        on = [what for what, key in INTERACTIONS if what not in off]
        return (
            *([f"{_and(on).capitalize()} are on, unless your TikTok settings turn them off"] if on else []),
            *([f"{_and(off).capitalize()} are off"] if off else []),
            ai_label(options, "is_aigc"),
            *cover(options, COVER_OPTION),
            *_commercial(options),
        )

    def publish(
        self, request: PublishRequest, checkpoint: Checkpoint | None, save: Callable[[Checkpoint], None]
    ) -> PublishResult:
        state: dict[str, str | int] = dict(checkpoint or {})
        if "publish_id" not in state:
            state = self._init(request, save)
        _, chunk_count = _chunks(request.file.stat().st_size)
        while int(state["next_chunk"]) < chunk_count:
            self._upload_chunk(request.file, state)
            state["next_chunk"] = int(state["next_chunk"]) + 1
            save(dict(state))
        return self._status(request, state)

    def _init(self, request: PublishRequest, save: Callable[[Checkpoint], None]) -> dict[str, str | int]:
        creator = self._post(CREATOR_INFO, idempotent=True)  # required before every post
        size = request.file.stat().st_size
        chunk_size, chunk_count = _chunks(size)
        source = {
            "source": "FILE_UPLOAD",
            "video_size": size,
            "chunk_size": chunk_size,
            "total_chunk_count": chunk_count,
        }
        max_s = creator.get("max_video_post_duration_sec")
        if isinstance(max_s, int) and request.media.duration_s > max_s:
            raise PlatformError(ErrorKind.INVALID, f"this account can post up to {max_s} s")
        if inbox(request):  # the inbox takes the file alone: privacy and caption are set in the app
            return self._started(self._post(INBOX_INIT, idempotent=False, json={"source_info": source}), creator, save)
        privacy = PRIVACY[request.visibility]
        offered = creator.get("privacy_level_options") or []
        if privacy not in offered:
            raise PlatformError(
                ErrorKind.INVALID, f"this account cannot post as {privacy} (TikTok offers: {', '.join(offered)})"
            )
        body = {"post_info": self._post_info(request, privacy, creator), "source_info": source}
        return self._started(self._post(INIT, idempotent=False, json=body), creator, save)

    @staticmethod
    def _started(
        data: Mapping[str, Any], creator: Mapping[str, Any], save: Callable[[Checkpoint], None]
    ) -> dict[str, str | int]:
        publish_id, upload_url = data.get("publish_id"), data.get("upload_url")
        if not publish_id:
            raise PlatformError(ErrorKind.UNCERTAIN, "TikTok accepted the post but returned no publish_id")
        # The pre-signed upload_url is kept in the checkpoint (the database) on purpose: resuming needs it, and
        # without it a resume would have to init again, which creates a second post. It expires (a chunk then gets
        # 403, docs/platforms/tiktok.md), so it is useless once stale.
        state: dict[str, str | int] = {
            "publish_id": str(publish_id),
            "upload_url": str(upload_url or ""),
            "next_chunk": 0,
            "username": str(creator.get("creator_username") or ""),
        }
        save(dict(state))
        if not upload_url:
            raise PlatformError(ErrorKind.UNCERTAIN, "TikTok returned a publish_id but no upload_url")
        return state

    @staticmethod
    def _post_info(request: PublishRequest, privacy: str, creator: Mapping[str, Any]) -> dict[str, str | int | bool]:
        options = request.options
        info: dict[str, str | int | bool] = {"privacy_level": privacy, "title": request.draft.text}
        for key in COMMERCIAL:
            info[key] = options.get(key) == "true"
        for key in BOOL_OPTIONS:
            if key in options:
                info[key] = options[key] == "true"
        for setting, key in CREATOR_SETTINGS:
            if creator.get(setting):  # the creator's own setting wins (content sharing guidelines)
                info[key] = True
        if COVER_OPTION in options:
            info[COVER_OPTION] = int(options[COVER_OPTION])
        return info

    def _upload_chunk(self, file: Path, state: Mapping[str, str | int]) -> None:
        index, size = int(state["next_chunk"]), file.stat().st_size
        chunk_size, count = _chunks(size)
        first = index * chunk_size
        last = size - 1 if index == count - 1 else first + chunk_size - 1
        content = read_range(file, first, last - first + 1)
        headers = {"Content-Type": video_content_type(file), "Content-Range": f"bytes {first}-{last}/{size}"}
        # The upload URL is pre-signed: no token goes with it. A chunk at a known offset is safe to repeat.
        try:
            self.api.call("PUT", str(state["upload_url"]), idempotent=True, headers=headers, content=content)
        except PlatformError as err:
            if err.kind is not ErrorKind.INVALID:
                raise
            # The post exists since init, and an earlier run may have sent its last chunk: an expired URL (403),
            # a missing task (404) or a range mismatch (416) never proves nothing was posted.
            raise PlatformError(ErrorKind.UNCERTAIN, f"the upload could not continue: {err.reason}") from None

    def _status(self, request: PublishRequest, state: Mapping[str, str | int]) -> PublishResult:
        publish_id = str(state["publish_id"])
        data = self._post(STATUS, idempotent=True, json={"publish_id": publish_id})
        status = _Status.parse(data, request, publish_id)
        if status.status == "FAILED":
            # A post TikTok rejected after accepting it ends the target, whatever the reason.
            raise PlatformError(ErrorKind.INVALID, f"TikTok rejected the post: {status.fail_reason}")
        if status.post_id is None:
            if status.status == COMPLETE:
                return Processing("published, waiting for TikTok's moderation to give the video id")
            return Processing(status.status.lower() or "processing")
        username = state.get("username")
        url = f"https://www.tiktok.com/@{username}/video/{status.post_id}" if status.public and username else None
        return Published(status.post_id, url)

    def reconcile(self, request: PublishRequest, checkpoint: Checkpoint | None) -> ReconcileResult:
        if not checkpoint or "publish_id" not in checkpoint:
            return CannotTell("the upload may have started before TikTok returned a publish_id; check the app")
        publish_id = str(checkpoint["publish_id"])
        try:
            data = self._post(STATUS, idempotent=True, json={"publish_id": publish_id})
        except PlatformError as error:
            if "invalid_publish_id" in error.reason:
                return NotFound()
            return CannotTell(error.reason)
        status = _Status.parse(data, request, publish_id)
        if status.status == "FAILED":
            return NotFound()
        if status.post_id is None:
            if status.status == COMPLETE:
                return CannotTell("TikTok published it but has not given the video id yet (moderation)")
            return CannotTell(f"TikTok still reports {status.status or 'no status'}")
        return Found(status.post_id)

    def readback(self, remote_id: str) -> RemotePost:
        if not remote_id.isdigit():
            return RemotePost(remote_id)  # a publish_id: private posts cannot be queried
        data = self._post(
            VIDEO_QUERY,
            idempotent=True,
            params={"fields": VIDEO_FIELDS},
            json={"filters": {"video_ids": [remote_id]}},
        )
        videos = data.get("videos") or []
        if not videos:
            raise PlatformError(ErrorKind.INVALID, f"TikTok returned no video {remote_id}")
        return self._remote(videos[0])

    def list_own(self, account_id: str) -> Iterator[RemotePost]:
        """Public videos only: TikTok's list leaves out private ones."""
        body: dict[str, int] = {"max_count": LIST_PAGE}
        while True:
            data = self._post(
                VIDEO_LIST, idempotent=True, account_id=account_id, params={"fields": VIDEO_FIELDS}, json=body
            )
            for video in data.get("videos") or []:
                yield self._remote(video)
            if not data.get("has_more") or data.get("cursor") is None:
                return
            body = {"max_count": LIST_PAGE, "cursor": int(data["cursor"])}

    @staticmethod
    def _remote(video: Mapping[str, Any]) -> RemotePost:
        # UNVERIFIED: video_description holds the caption as posted; both read-back fields stop at 150 chars.
        text = video.get("video_description") or video.get("title")
        duration = video.get("duration")
        return RemotePost(
            remote_id=str(video["id"]),
            url=_bare(video.get("share_url")),
            text=text if text is not None and len(text) < READBACK_TEXT_MAX else None,  # longer may be cut
            duration_s=float(duration) if duration is not None else None,
        )


def _bare(url: str | None) -> str | None:
    """share_url carries tracking and the app's client key in its query: keep only the link itself."""
    return urlunsplit(urlsplit(url)._replace(query="", fragment="")) if url else None
