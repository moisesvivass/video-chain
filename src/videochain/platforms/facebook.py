"""Facebook Page Reels through the Graph API: start a video_reels session, send the file to rupload, then
finish it as PUBLISHED or SCHEDULED. Facts: docs/platforms/facebook.md."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import Any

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
    ScheduleWindow,
    Visibility,
)
from ..domain.rules import not_yes_no
from ._http import ai_label, bearer, numeric_id
from .meta import GRAPH, GRAPH_VERSION, RUPLOAD, GraphPlatform, graph_time, pages, rupload

FACEBOOK = "https://www.facebook.com"
FAILED_UPLOAD = ("upload_failed", "expired")
LIVE = ("published", "scheduled")
PHASES = ("processing_phase", "publishing_phase")
ASPECT_SLACK = 0.01  # 480x854 and similar rounded sizes count as 9:16
POST_FIELDS = "id,description,permalink_url,created_time"


def _absolute(url: object) -> str | None:
    """permalink_url can be a path on facebook.com. UNVERIFIED: which form Reels return."""
    if not isinstance(url, str) or not url:
        return None
    return FACEBOOK + url if url.startswith("/") else url


def _post(item: dict[str, Any]) -> RemotePost:
    """A video as Graph returns it. Only a read of one video asks for `status`, which holds the publish time
    of a scheduled Reel; a listed one has its creation time."""
    publish_time = item.get("status", {}).get("publishing_phase", {}).get("publish_time")
    # UNVERIFIED: whether the title comes back as `title` or `name`, so it is not read back.
    return RemotePost(
        remote_id=str(item["id"]),
        url=_absolute(item.get("permalink_url")),
        text=item.get("description"),
        visibility=Visibility.PUBLIC,
        publish_at=graph_time(publish_time) or graph_time(item.get("created_time")),
    )


# The Reels API has no branded content field (docs/platforms/facebook.md): a paid post is marked in the app.
NO_PAID_LABEL = "No 'Paid partnership' label: Facebook's API cannot add one, so if a brand pays, add it in Facebook"


class FacebookPlatform(GraphPlatform):
    """Reels on one Facebook Page. `account_id` is the Page id.

    Token: `tokens.access_token("facebook", page_id)` must return that Page's access token. It comes from the
    person's OAuth login with `meta.OAUTH`: exchange the user token for a long-lived one
    (`grant_type=fb_exchange_token`), then `GET /me/accounts`, which lists each Page's `id` and `access_token`.
    A Page token taken from a long-lived user token does not expire; store it under the Page id.

    Options: `is_ai_generated` ("true" or "false", default false).
    Checkpoint: `video_id` (saved right after the start call) and `phase`: "started", then "uploaded", then
    "finished" (saved right after the finish call, which publishes or schedules)."""

    name = "facebook"
    capabilities = Capabilities(
        sends=frozenset({"title", "text"}),
        visibilities=frozenset({Visibility.PUBLIC}),
        # Meta wants more than 10 minutes ahead: one more minute leaves room between approval and the call.
        native_schedule=ScheduleWindow(min_ahead=timedelta(minutes=11), max_ahead=timedelta(days=29)),
        readback_fields=frozenset({"text", "visibility", "publish_at"}),
        options=frozenset({"is_ai_generated"}),
        limits=Limits(min_duration_s=3, max_duration_s=90),
        notes=(
            "Reels on a Facebook Page are always public.",
            "Meta allows 30 Reels published through the API per Page in 24 hours.",
        ),
    )

    def validate(self, request: PublishRequest) -> list[Problem]:
        out: list[Problem] = []
        media = request.media
        if not 9 / 16 - ASPECT_SLACK <= media.width / media.height <= 16 / 9 + ASPECT_SLACK:
            out.append(Problem("media", f"{media.width}x{media.height} is outside the 16:9 to 9:16 range"))
        if min(media.width, media.height) < 540 or max(media.width, media.height) < 960:
            out.append(Problem("media", f"{media.width}x{media.height} is under the 540x960 minimum"))
        if media.fps and not 24 <= media.fps <= 60:
            out.append(Problem("media", f"{media.fps:g} fps is outside 24 to 60 fps"))
        out.extend(not_yes_no(request.options, ("is_ai_generated",)))
        return out

    def declares(self, request: PublishRequest) -> tuple[str, ...]:
        return (ai_label(request.options, "is_ai_generated"), NO_PAID_LABEL)

    def publish(
        self, request: PublishRequest, checkpoint: Checkpoint | None, save: Callable[[Checkpoint], None]
    ) -> PublishResult:
        reels = f"{GRAPH}/{self.account_id}/video_reels"
        if checkpoint is None:
            start = self.api.json(
                "POST", reels, idempotent=False, data={"upload_phase": "start"}, headers=bearer(self._token())
            )
            video_id, phase = str(start["video_id"]), "started"
            save({"video_id": video_id, "phase": phase})
        else:
            video_id, phase = str(checkpoint["video_id"]), str(checkpoint["phase"])

        if phase == "started":
            offset = 0  # a new session holds nothing; a resumed one says how much arrived
            if checkpoint is not None:
                status = self._get(f"{GRAPH}/{video_id}", "status").get("status", {})
                offset = int(status.get("uploading_phase", {}).get("bytes_transfered", 0))
            if offset < request.file.stat().st_size:
                url = f"{RUPLOAD}/video-upload/{GRAPH_VERSION}/{video_id}"
                rupload(self.api, url, self._token(), request.file, offset)
            phase = "uploaded"
            save({"video_id": video_id, "phase": phase})

        if phase == "uploaded":
            done = self.api.json(
                "POST", reels, idempotent=False, data=self._finish(request, video_id), headers=bearer(self._token())
            )
            save({"video_id": video_id, "phase": "finished"})
            if done.get("success") is not True:
                raise PlatformError(ErrorKind.UNCERTAIN, f"the finish call did not succeed: {done.get('message', '')}")

        return self._poll(video_id)

    def _finish(self, request: PublishRequest, video_id: str) -> dict[str, str]:
        data = {"upload_phase": "finish", "video_id": video_id, "description": request.draft.text}
        if request.draft.title:
            data["title"] = request.draft.title
        if request.publish_at is not None:
            data |= {"video_state": "SCHEDULED", "scheduled_publish_time": str(int(request.publish_at.timestamp()))}
        else:
            data["video_state"] = "PUBLISHED"
        if request.options.get("is_ai_generated") == "true":
            data["is_ai_generated"] = "true"
        return data

    def _poll(self, video_id: str) -> PublishResult:
        data = self._get(f"{GRAPH}/{video_id}", "status,permalink_url")
        status = data.get("status", {})
        video_status = status.get("video_status", "")
        if video_status in FAILED_UPLOAD:
            raise PlatformError(ErrorKind.UNCERTAIN, f"the upload session ended as {video_status}")
        failed = [p for p in PHASES if status.get(p, {}).get("status") == "error"]
        if failed or video_status == "error":
            error = status.get(failed[0], {}).get("error") if failed else None
            message = error.get("message") if isinstance(error, dict) else None
            raise PlatformError(ErrorKind.INVALID, f"Facebook rejected the video: {message or 'processing error'}")
        if status.get("publishing_phase", {}).get("publish_status") in LIVE:
            return Published(video_id, _absolute(data.get("permalink_url")))
        return Processing(f"video {video_status or 'processing'}")

    def reconcile(self, request: PublishRequest, checkpoint: Checkpoint | None) -> ReconcileResult:
        if checkpoint is None:  # no session was saved, so the finish call that publishes never ran
            return NotFound()
        video_id = str(checkpoint["video_id"])
        try:
            data = self._get(f"{GRAPH}/{video_id}", "status,permalink_url")
        except PlatformError as err:
            return CannotTell(err.reason)
        status = data.get("status", {})
        publishing = status.get("publishing_phase", {})
        if publishing.get("publish_status") in LIVE:
            return Found(video_id, _absolute(data.get("permalink_url")))
        never_finished = checkpoint.get("phase") == "started"  # the finish call comes only after "uploaded"
        failed = publishing.get("status") == "error" or status.get("video_status") in (*FAILED_UPLOAD, "error")
        if never_finished or failed:
            return NotFound()
        return CannotTell(f"publishing is {publishing.get('status', 'unknown')}")

    def readback(self, remote_id: str) -> RemotePost:
        video_id = numeric_id(remote_id, "Facebook video")
        return _post(self._get(f"{GRAPH}/{video_id}", f"{POST_FIELDS},status"))

    def list_own(self, account_id: str) -> Iterator[RemotePost]:
        url = f"{GRAPH}/{account_id}/video_reels"
        for item in pages(self.api, url, {"fields": POST_FIELDS}, bearer(self._token())):
            yield _post(item)
