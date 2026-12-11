"""Pinterest: a video Pin through API v5 (docs/platforms/pinterest.md).

Flow: register the media (`POST /v5/media`), upload the file to the S3 form it returns, poll the media until
it has succeeded, then create the Pin on the person's board (`POST /v5/pins`). Pinterest has no scheduling in
its API, so a scheduled target waits as `queued` and is published when due.

Options read from `request.options`:
- `board_id` (required): the board the Pin goes on.
- `cover_image_url` (optional): the cover image. Without it the cover is a frame of the video.
- `cover_key_frame_s` (optional, default 0): which second of the video is the cover, when there is no URL.
- `link` (optional): where the Pin links to."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from datetime import datetime
from typing import Any

import httpx

from ..domain.errors import ErrorKind, PlatformError
from ..domain.models import (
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
    Visibility,
)
from ..domain.oauth import OAuthSpec
from ..domain.ports import TokenProvider
from ._http import Api, bearer, json_body, numeric_id, reason_of, retry_after

API = "https://api.pinterest.com/v5"
VIDEO_SUFFIXES = (".mp4", ".mov", ".m4v")
RECONCILE_PAGE = 50
LIST_PAGE = 100

# The token endpoint wants HTTP Basic client auth (client_id:client_secret), not the secret in the form body.
# No PKCE is documented.
OAUTH = OAuthSpec(
    authorize_url="https://www.pinterest.com/oauth/",
    token_url=f"{API}/oauth/token",
    scopes=("boards:read", "boards:write", "pins:read", "pins:write"),
    pkce=None,
    scope_separator=",",
    client_auth="basic",
)


def classify(response: httpx.Response, now: datetime) -> PlatformError | None:
    """Pinterest's error table, by status alone, so a success is None. Anything else falls back to the status."""
    status, reason = response.status_code, reason_of(response)
    if status == 429:
        # UNVERIFIED: x-ratelimit-reset read as seconds until the reset; the docs only name the header
        until = retry_after(response, now, "x-ratelimit-reset") or retry_after(response, now)
        return PlatformError(ErrorKind.LIMIT, reason, until)
    if status == 401:  # code 2: the token expired or is invalid
        return PlatformError(ErrorKind.AUTH, reason)
    if status == 403:
        message = str(json_body(response).get("message", ""))
        if "PINNER_DATA_ACCESS_DENIED" in message:
            return PlatformError(ErrorKind.INVALID, reason)
        if "scope" in message.lower():  # the token lacks a scope: reconnect asking for it
            return PlatformError(ErrorKind.AUTH, reason)
        return PlatformError(ErrorKind.INVALID, reason)
    if status in (400, 404):  # bad fields, missing cover, board or media not found
        return PlatformError(ErrorKind.INVALID, reason)
    return None


def _pin_url(pin_id: str) -> str:
    return f"https://www.pinterest.com/pin/{pin_id}/"  # UNVERIFIED: the API returns no public URL field


def _post(pin: dict[str, Any]) -> RemotePost:
    media = pin.get("media") or {}
    duration_ms = media.get("duration")
    pin_id = str(pin["id"])
    return RemotePost(
        remote_id=pin_id,
        url=_pin_url(pin_id),
        title=pin.get("title"),
        text=pin.get("description"),
        duration_s=duration_ms / 1000 if isinstance(duration_ms, int | float) else None,
    )


class PinterestPlatform:
    name = "pinterest"
    capabilities = Capabilities(
        sends=frozenset({"title", "text"}),
        visibilities=frozenset({Visibility.PUBLIC}),
        native_schedule=None,
        readback_fields=frozenset({"title", "text", "duration_s"}),
        options=frozenset({"board_id", "cover_image_url", "cover_key_frame_s", "link"}),
        limits=Limits(min_duration_s=4, max_duration_s=300, title_max=100, text_max=800),
        notes=(
            "With Trial access, Pins are visible only to you. Standard access is needed for public Pins.",
            "A Pin on a secret board is visible only to you; on a public board, to everyone.",
            "Pinterest cannot schedule through its API: the computer must be on when the Pin is due.",
            "Trial access allows 300 Pins/uploads a day per app.",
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
        self.tokens, self.account_id = tokens, account_id
        self.api = Api(http, classify, now, sleep)

    def _auth(self, account_id: str | None = None) -> dict[str, str]:
        return bearer(self.tokens.access_token(self.name, account_id or self.account_id))

    def validate(self, request: PublishRequest) -> list[Problem]:
        problems: list[Problem] = []
        board_id = request.options.get("board_id", "")
        if not board_id:
            problems.append(Problem("options.board_id", "Pinterest needs the board the Pin goes on."))
        elif not board_id.isdigit():
            problems.append(Problem("options.board_id", f"not a Pinterest board id: {board_id!r}"))
        frame = request.options.get("cover_key_frame_s", "0")
        if not frame.isdigit():
            problems.append(Problem("options.cover_key_frame_s", "must be a whole number of seconds."))
        if request.file.suffix.lower() not in VIDEO_SUFFIXES:
            problems.append(Problem("file", "Pinterest takes .mp4, .mov or .m4v videos."))
        return problems

    def account_name(self) -> str:
        return ""  # Pinterest gives it only with a permission this app does not ask for

    def declares(self, request: PublishRequest) -> tuple[str, ...]:
        return (f"It goes on the board {request.options.get('board_id', '(none chosen)')}",)

    def publish(
        self, request: PublishRequest, checkpoint: Checkpoint | None, save: Callable[[Checkpoint], None]
    ) -> PublishResult:
        state: dict[str, str | int] = dict(checkpoint or {})
        if "pin_id" in state:
            pin_id = str(state["pin_id"])
            return Published(pin_id, _pin_url(pin_id))
        if "media_id" not in state:
            # A registered media object publishes nothing, so it is saved only once its file is on S3. The upload
            # parameters hold a short-lived S3 credential: they stay in memory and never reach the database. If
            # the upload fails, the next run registers a new media object.
            media = self.api.json(
                "POST", f"{API}/media", idempotent=False, headers=self._auth(), json={"media_type": "video"}
            )
            self._upload(request, str(media["upload_url"]), dict(media["upload_parameters"]))
            state = {"media_id": str(media["media_id"])}
            save(state)
        media_id = numeric_id(str(state["media_id"]), "Pinterest media")
        status = self.api.json("GET", f"{API}/media/{media_id}", idempotent=True, headers=self._auth())["status"]
        if status == "failed":
            raise PlatformError(ErrorKind.INVALID, f"Pinterest could not process the video (media {media_id})")
        if status != "succeeded":
            return Processing(f"media {status}")
        pin = self.api.json(
            "POST", f"{API}/pins", idempotent=False, headers=self._auth(), json=self._pin_body(request, media_id)
        )
        pin_id = str(pin["id"])
        save({**state, "pin_id": pin_id})
        return Published(pin_id, _pin_url(pin_id))

    def _upload(self, request: PublishRequest, url: str, fields: dict[str, str]) -> None:
        """The S3 form upload. No Authorization header: the token must never reach S3. httpx streams the file in
        chunks and rewinds it on a retry; uploading to the same key again only overwrites it."""
        with request.file.open("rb") as file:
            # UNVERIFIED: the file part name `file` is the S3 convention; the docs do not name it
            self.api.call("POST", url, idempotent=True, data=fields, files={"file": (request.file.name, file)})

    def _pin_body(self, request: PublishRequest, media_id: str) -> dict[str, Any]:
        options = request.options
        source: dict[str, Any] = {"source_type": "video_id", "media_id": media_id}
        if options.get("cover_image_url"):
            source["cover_image_url"] = options["cover_image_url"]
        else:  # UNVERIFIED: the guide says a cover URL avoids a 400; a key frame alone may not
            source["cover_image_key_frame_time"] = int(options.get("cover_key_frame_s", "0"))
        body: dict[str, Any] = {
            "board_id": options["board_id"],
            "title": request.draft.title,
            "description": request.draft.text,
            "media_source": source,
        }
        if options.get("link"):
            body["link"] = options["link"]
        return body

    def reconcile(self, request: PublishRequest, checkpoint: Checkpoint | None) -> ReconcileResult:
        state = checkpoint or {}
        if "pin_id" in state:
            try:
                post = self.readback(str(state["pin_id"]))
            except PlatformError as error:
                if error.reason.startswith("HTTP 404"):
                    return NotFound()
                raise
            return Found(post.remote_id, post.url)
        if "media_id" not in state:  # the media id is saved once its file is on S3, and the Pin comes after
            return NotFound()
        # No idempotency key exists: look for a Pin with this exact title and description on the board.
        board_id = numeric_id(request.options.get("board_id", ""), "Pinterest board")
        page = self.api.json(
            "GET",
            f"{API}/boards/{board_id}/pins",
            idempotent=True,
            headers=self._auth(),
            params={"page_size": RECONCILE_PAGE},
        )
        for pin in page.get("items", []):
            if pin.get("title") == request.draft.title and pin.get("description") == request.draft.text:
                return Found(str(pin["id"]), _pin_url(str(pin["id"])))
        return NotFound()

    def readback(self, remote_id: str) -> RemotePost:
        pin_id = numeric_id(remote_id, "Pinterest Pin")
        return _post(self.api.json("GET", f"{API}/pins/{pin_id}", idempotent=True, headers=self._auth()))

    def list_own(self, account_id: str) -> Iterator[RemotePost]:
        params: dict[str, str | int] = {"page_size": LIST_PAGE, "creative_types": "VIDEO"}
        while True:
            # UNVERIFIED: the page shape {items, bookmark}
            page = self.api.json("GET", f"{API}/pins", idempotent=True, headers=self._auth(account_id), params=params)
            yield from (_post(pin) for pin in page.get("items", []))
            if not page.get("bookmark"):
                return
            params["bookmark"] = page["bookmark"]
