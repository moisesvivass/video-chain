"""Instagram Reels through the Instagram Graph API with Facebook Login for Business (the account is linked to
a Facebook Page): a resumable container, the file sent to rupload, a status poll, then media_publish.
Facts: docs/platforms/instagram.md (its Errors, Limits and Read-back sections; the resumable upload is the
Facebook Login path that sheet mentions)."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from ..domain.compare import plain
from ..domain.errors import ErrorKind, PlatformError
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
    Visibility,
)
from ..domain.rules import not_yes_no
from ._http import REASON_MAX, ai_label, bearer, by_status, cover, numeric_id
from .meta import GRAPH, GRAPH_VERSION, RUPLOAD, GraphPlatform, graph_time, kind_of, pages, rupload

PAID_OPTION = "is_paid_partnership"  # Instagram's "Paid partnership" label, with Facebook Login only
BOOL_OPTIONS = ("share_to_feed", "is_ai_generated", PAID_OPTION)
THUMB_OPTION = "thumb_offset"
MEDIA_FIELDS = "id,caption,permalink,timestamp,media_type"
HASHTAGS_MAX, MENTIONS_MAX = 30, 20
RECENT = "10"  # how many recent posts reconcile looks through
# media_publish may answer with a live Reel and what it left out (`config_issue`, Oct 5 2026). Said to the person;
# any other value is named by its code, which is kept only if it looks like one.
DROPPED = {
    "CAPTION_NOT_ATTACHED": "Instagram published the Reel without its text: add the text in the Instagram app",
    "USER_TAGGING_FAILURE": "Instagram published the Reel without its tagged people: tag them in the Instagram app",
}
ISSUE_CODE = re.compile(r"[A-Z][A-Z_]{0,63}")


def dropped(issue: str) -> str:
    """What the person is told about a `config_issue` (one code, or several joined by commas); empty when none."""
    said = []
    for code in filter(None, (part.strip().upper() for part in issue.split(","))):
        if code in DROPPED:
            said.append(DROPPED[code])
        else:
            named = code if ISSUE_CODE.fullmatch(code) else "an issue it did not name"
            said.append(
                f"Instagram published the Reel but left part of it out ({named}): check it in the Instagram app"
            )
    return "; ".join(dict.fromkeys(said))


def issue_of(answer: dict[str, Any]) -> str:
    """media_publish's `config_issue` as text for the checkpoint: the reference shows one string; a list is
    joined in case it ever comes as one."""
    issue = answer.get("config_issue") or ""
    codes = issue if isinstance(issue, list) else [issue]
    return ",".join(str(code) for code in codes)[:200]


def _post(item: dict[str, Any]) -> RemotePost:
    return RemotePost(
        remote_id=str(item["id"]),
        url=item.get("permalink"),
        text=item.get("caption") or "",  # absent when the Reel has none, which must not pass as a match
        visibility=Visibility.PUBLIC,
        publish_at=graph_time(item.get("timestamp")),
    )


class InstagramPlatform(GraphPlatform):
    """Reels on one Instagram professional account linked to a Facebook Page. `account_id` is the Instagram
    user id (the Page's `instagram_business_account.id`).

    Token: `tokens.access_token("instagram", ig_user_id)` must return the access token of the linked Page. It
    comes from the person's OAuth login with `meta.OAUTH`: exchange the user token for a long-lived one
    (`grant_type=fb_exchange_token`), then `GET /me/accounts?fields=id,access_token,instagram_business_account`
    and store each Page's `access_token` under its `instagram_business_account.id`.

    Instagram cannot schedule through the API: the chain queues the target and publishes when it is due.

    Options: `share_to_feed` ("true" or "false"), `thumb_offset` (milliseconds into the video for the cover),
    `is_ai_generated` and `is_paid_partnership` ("true" or "false").
    Checkpoint: `container_id` (saved right after the container is created) and `phase`: "created", then
    "uploaded", then "published" together with `media_id` and any `config_issue` (saved right after media_publish)."""

    name = "instagram"
    capabilities = Capabilities(
        visibilities=frozenset({Visibility.PUBLIC}),
        native_schedule=None,
        readback_fields=frozenset({"text", "visibility"}),
        options=frozenset({*BOOL_OPTIONS, THUMB_OPTION}),
        limits=Limits(min_duration_s=3, max_duration_s=15 * 60, max_bytes=300 * 1024 * 1024, text_max=2200),
        notes=(
            "Instagram Reels are always public.",
            "Instagram cannot schedule through its API: the computer must be on when the post is due.",
            "Reels with licensed audio cannot be downloaded back through the API.",
        ),
    )

    def validate(self, request: PublishRequest) -> list[Problem]:
        out: list[Problem] = []
        media, text, options = request.media, request.draft.text, request.options
        if media.width > 1920:
            out.append(Problem("media", f"{media.width} px wide is over the 1920 px limit"))
        if media.fps and not 23 <= media.fps <= 60:
            out.append(Problem("media", f"{media.fps:g} fps is outside 23 to 60 fps"))
        if len(re.findall(r"#\w", text)) > HASHTAGS_MAX:
            out.append(Problem("text", f"more than {HASHTAGS_MAX} hashtags"))
        if len(re.findall(r"@\w", text)) > MENTIONS_MAX:
            out.append(Problem("text", f"more than {MENTIONS_MAX} @ mentions"))
        out.extend(not_yes_no(options, BOOL_OPTIONS))
        offset = options.get(THUMB_OPTION, "0")
        if not offset.isdigit() or int(offset) > media.duration_s * 1000:
            out.append(Problem("options", "thumb_offset must be milliseconds within the video"))
        return out

    def declares(self, request: PublishRequest) -> tuple[str, ...]:
        options = request.options
        return (
            "Shows only in your Reels tab"
            if options.get("share_to_feed") == "false"
            else "Can show in the feed as well as in Reels",
            ai_label(options, "is_ai_generated"),
            # UNVERIFIED live (docs/platforms/instagram.md): said as asked, not as done
            "Asks Instagram for its 'Paid partnership' label"
            if options.get(PAID_OPTION) == "true"
            else "No 'Paid partnership' label",
            *cover(options, THUMB_OPTION),
        )

    def publish(
        self, request: PublishRequest, checkpoint: Checkpoint | None, save: Callable[[Checkpoint], None]
    ) -> PublishResult:
        if checkpoint is not None and "media_id" in checkpoint:
            return self._published(str(checkpoint["media_id"]), str(checkpoint.get("config_issue", "")))

        if checkpoint is None:
            self._check_quota()
            created = self.api.json(
                "POST",
                f"{GRAPH}/{self.account_id}/media",
                idempotent=False,
                data=self._container(request),
                headers=bearer(self._token()),
            )
            container, phase = str(created["id"]), "created"
            save({"container_id": container, "phase": phase})
        else:
            container, phase = str(checkpoint["container_id"]), str(checkpoint["phase"])

        if phase == "created":
            # UNVERIFIED: whether ig-api-upload resumes at an offset; a resumed upload starts again from 0.
            url = f"{RUPLOAD}/ig-api-upload/{GRAPH_VERSION}/{container}"
            rupload(self.api, url, self._token(), request.file)
            save({"container_id": container, "phase": "uploaded"})

        status = self._get(f"{GRAPH}/{container}", "status_code,status")
        match status.get("status_code"):
            case "FINISHED":
                pass
            case "IN_PROGRESS":
                return Processing("Instagram is processing the video")
            case "EXPIRED":
                raise PlatformError(ErrorKind.INVALID, "the container expired before it was published")
            case "PUBLISHED":  # published by an earlier call whose answer was lost
                raise PlatformError(ErrorKind.UNCERTAIN, "the container is published but its media id was not saved")
            case _:
                raise self._container_error(str(status.get("status", "")))

        try:
            published = self.api.json(
                "POST",
                f"{GRAPH}/{self.account_id}/media_publish",
                idempotent=False,
                data={"creation_id": container},
                headers=bearer(self._token()),
            )
        except PlatformError as err:
            if err.kind is ErrorKind.TRANSIENT:  # 9007 not ready, or nothing changed: poll again later
                return Processing("Instagram is not ready to publish yet")
            if err.kind is ErrorKind.INVALID and self._is_published(container):
                raise PlatformError(ErrorKind.UNCERTAIN, f"published, though Instagram said: {err.reason}") from None
            raise
        media_id, issue = str(published["id"]), issue_of(published)
        done: Checkpoint = {"container_id": container, "phase": "published", "media_id": media_id}
        save({**done, "config_issue": issue} if issue else done)
        return self._published(media_id, issue)

    def _is_published(self, container: str) -> bool:
        """Whether the container went out; True when Instagram will not say, so nothing is posted again."""
        try:
            return self._get(f"{GRAPH}/{container}", "status_code").get("status_code") == "PUBLISHED"
        except PlatformError:
            return True

    def _container(self, request: PublishRequest) -> dict[str, str]:
        data = {"media_type": "REELS", "upload_type": "resumable", "caption": request.draft.text}
        for key in ("share_to_feed", THUMB_OPTION):
            if key in request.options:
                data[key] = request.options[key]
        for label in ("is_ai_generated", PAID_OPTION):  # sent only when on: off is Instagram's default
            if request.options.get(label) == "true":
                data[label] = "true"
        return data

    def _check_quota(self) -> None:
        """Instagram counts API posts over a moving 24 hours: a full quota is a limit, before anything exists."""
        data = self._get(f"{GRAPH}/{self.account_id}/content_publishing_limit", "quota_usage,config").get("data", [])
        if not data:
            return
        usage, total = data[0].get("quota_usage", 0), data[0].get("config", {}).get("quota_total")
        if isinstance(total, int) and usage >= total:
            raise PlatformError(ErrorKind.LIMIT, f"the daily publishing limit is used ({usage} of {total})")

    @staticmethod
    def _container_error(status: str) -> PlatformError:
        """A container in ERROR: its `status` names a subcode. One the table knows keeps its kind; any other
        is uncertain, as the sheet says."""
        match = re.search(r"\b(2207\d{3})\b", status)
        kind = kind_of(None, int(match.group(1))) if match else None
        if kind is ErrorKind.TRANSIENT:  # the container is dead either way: nothing was posted
            kind = ErrorKind.INVALID
        reason = f"Instagram could not process the video: {status}"[:REASON_MAX]
        return PlatformError(kind or ErrorKind.UNCERTAIN, reason)

    def _published(self, media_id: str, issue: str = "") -> Published:
        """The post is live: a failed link lookup must not turn it into a failure, nor what Instagram left out."""
        try:
            link = self._get(f"{GRAPH}/{media_id}", "permalink").get("permalink")
        except PlatformError:
            link = None
        return Published(media_id, link, dropped(issue))

    def reconcile(self, request: PublishRequest, checkpoint: Checkpoint | None) -> ReconcileResult:
        if checkpoint is None:  # no container was saved, so nothing could be published
            return NotFound()
        try:
            if "media_id" in checkpoint:
                post = self._published(str(checkpoint["media_id"]))
                return Found(post.remote_id, post.url)
            status = self._get(f"{GRAPH}/{checkpoint['container_id']}", "status_code")
            if status.get("status_code") != "PUBLISHED":
                return NotFound()
            recent = self._get(f"{GRAPH}/{self.account_id}/media", MEDIA_FIELDS, limit=RECENT)
        except PlatformError as err:
            return CannotTell(err.reason)
        for item in recent.get("data", []):
            if plain(item.get("caption") or "") == plain(request.draft.text):
                return Found(str(item["id"]), item.get("permalink"))
        return CannotTell("the container is published but no recent post has the approved caption")

    def readback(self, remote_id: str) -> RemotePost:
        return _post(self._get(f"{GRAPH}/{numeric_id(remote_id, 'Instagram media')}", MEDIA_FIELDS))

    def list_own(self, account_id: str) -> Iterator[RemotePost]:
        url = f"{GRAPH}/{account_id}/media"
        for item in pages(self.api, url, {"fields": MEDIA_FIELDS}, bearer(self._token())):
            if item.get("media_type") == "VIDEO":
                yield _post(item)

    def download(self, account_id: str, remote_id: str, dest: Path) -> Path | None:
        """Download one's own Reel to `dest`. None when Meta withholds `media_url` (licensed audio)."""
        media_url = self._get(f"{GRAPH}/{numeric_id(remote_id, 'Instagram media')}", "media_url").get("media_url")
        if not media_url:
            return None
        partial = dest.with_name(dest.name + ".part")
        with self.http.stream("GET", media_url) as response:  # a CDN link: no token goes with it
            if response.status_code >= 400:
                response.read()
                raise by_status(response, idempotent=True, now=self.now())
            with partial.open("wb") as file:
                for chunk in response.iter_bytes():
                    file.write(chunk)
        partial.replace(dest)
        return dest
