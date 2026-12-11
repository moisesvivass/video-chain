"""What every service needs, built once by the CLI (or a test) and passed in."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

from ..domain.models import Problem, PublishRequest, Visibility
from ..domain.ports import Clock, Platform
from ..domain.rules import check, most_private, unavailable_visibility, unknown_options
from ..store.events import EventLog
from ..store.posts import PostRepo
from ..store.records import TargetRecord
from ..store.targets import TargetRepo


class NotReady(ValueError):
    """The target is missing something a person must add first."""


class Refused(ValueError):
    """The chain will not do this to the target in its current state. Nothing was sent."""


def refuse_unknown_options(ctx: Context, platform: str, options: Mapping[str, str], where: str = "") -> None:
    """Say at once, when options are set, what the review screen would otherwise say later. `where` names
    where the options came from, when the person would not look for them on the command line."""
    problems = unknown_options(options, ctx.platform(platform).capabilities)
    if problems:
        raise Refused(f"{platform}: " + "; ".join(p.message for p in problems) + where)


def visibility_on(ctx: Context, platform: str, chosen: Visibility | None) -> Visibility:
    """The visibility a post gets on this platform: the person's choice, refused at once when the platform
    does not offer it, or with no choice the most private one it offers (public, on Instagram)."""
    caps = ctx.platform(platform).capabilities
    visibility = chosen or most_private(caps)
    problems = unavailable_visibility(visibility, caps)
    if problems:
        raise Refused(f"{platform}: {problems[0].message}")
    return visibility


class HasProblems(ValueError):
    """The request breaks a platform rule: the person must fix the draft or its settings."""

    def __init__(self, problems: list[Problem]) -> None:
        super().__init__("; ".join(f"{p.field}: {p.message}" for p in problems))
        self.problems = problems


def post_folder(work_dir: Path, post_id: int) -> Path:
    """Where the chain keeps one post's working files (frames, a muted copy)."""
    return work_dir / f"post-{post_id}"


@dataclass(frozen=True)
class Context:
    posts: PostRepo
    targets: TargetRepo
    events: EventLog
    platforms: Mapping[str, Platform]
    clock: Clock
    accounts: Mapping[str, str] = field(default_factory=dict)  # the account each platform posts to now

    def platform(self, name: str) -> Platform:
        try:
            return self.platforms[name]
        except KeyError:
            raise NotReady(f"the {name} platform is not enabled or not connected") from None

    def request_for(self, target: TargetRecord) -> PublishRequest:
        """The exact request that would be published for this target: what a person approves."""
        draft = self.targets.draft(target.id)
        if draft is None:
            raise NotReady(f"target {target.id} has no draft yet")
        post = self.posts.get(target.post_id)
        return PublishRequest(
            target_id=target.id,
            platform=target.platform,
            account_id=target.account_id,
            file=target.prepared_path or post.source_path,
            file_sha256=target.prepared_sha256 or post.source_sha256,
            media=post.media,
            draft=draft,
            visibility=target.visibility,
            sound=target.sound,
            publish_at=target.publish_at,
            options=target.options,
        )

    def due_at(self, request: PublishRequest) -> datetime | None:
        """When the chain itself must start the upload: the scheduled time on a platform that cannot schedule."""
        native = self.platform(request.platform).capabilities.native_schedule
        return request.publish_at if native is None else None

    def outgoing(self, request: PublishRequest) -> PublishRequest:
        """What is sent: without the time when the chain did the scheduling, since the platform cannot."""
        return replace(request, publish_at=None) if self.due_at(request) else request

    def adapter_request(self, target: TargetRecord) -> PublishRequest:
        """The request as an adapter receives it."""
        return self.outgoing(self.request_for(target))

    def problems(self, request: PublishRequest, now: datetime) -> list[Problem]:
        platform = self.platform(request.platform)
        return [
            *self._other_account(request),
            *check(request, platform.capabilities, now),
            *platform.validate(request),
        ]

    def _other_account(self, request: PublishRequest) -> list[Problem]:
        """A post made for one account never goes out on another: the person approved it for the first."""
        if self.accounts.get(request.platform, request.account_id) == request.account_id:
            return []
        reason = f"{request.platform} is now connected to another account than this post was made for"
        return [Problem("account", f"{reason}: cancel it and add the video again")]


# Well above every platform's own limit (the longest caption is 5,000 characters), so they never stand in for
# the platform's checks: they only stop a runaway draft from filling the database.
MAX_TITLE, MAX_TEXT, MAX_TAGS = 1_000, 20_000, 100


def refuse_oversized(title: str | None, text: str | None, tags: tuple[str, ...] | None) -> None:
    if title is not None and len(title) > MAX_TITLE:
        raise Refused(f"the title is {len(title)} characters; no platform takes more than a few hundred")
    if text is not None and len(text) > MAX_TEXT:
        raise Refused(f"the text is {len(text)} characters; the longest a platform takes is 5,000")
    if tags is not None and (len(tags) > MAX_TAGS or any(len(t) > MAX_TITLE for t in tags)):
        raise Refused(f"{len(tags)} tags, or a tag that long, is more than any platform takes")
