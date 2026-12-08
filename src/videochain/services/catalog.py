"""Old videos: what is already published where, which master file each one is, and where it is missing."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path

from ..domain.models import MediaInfo, RemotePost
from ..domain.ports import SupportsCatalog, SupportsDownload
from ..media.masters import DURATION_TOLERANCE_S, durations, matching
from .context import Context, NotReady

PER_PLATFORM = 50


@dataclass
class OldVideo:
    """One video, as found on one or more platforms."""

    duration_s: float
    posts: dict[str, RemotePost] = field(default_factory=dict)  # platform -> its post
    masters: list[Path] = field(default_factory=list)
    missing_on: list[str] = field(default_factory=list)


def catalog(
    ctx: Context,
    accounts: Mapping[str, str],
    masters_dir: Path | None,
    probe: Callable[[Path], MediaInfo],
    per_platform: int = PER_PLATFORM,
) -> list[OldVideo]:
    """The person's recent posts on every platform that can list them, grouped into videos by length."""
    found: list[OldVideo] = []
    for name, account in accounts.items():
        platform = ctx.platforms.get(name)
        if name == "local" or not isinstance(platform, SupportsCatalog):
            continue
        for post in islice(platform.list_own(account), per_platform):
            if post.duration_s is None:
                continue
            _video_for(found, name, post.duration_s).posts[name] = post
    masters = durations(masters_dir, probe) if masters_dir else []
    publishable = [name for name in accounts if name != "local"]
    for video in found:
        video.masters = matching(masters, video.duration_s)
        video.missing_on = [name for name in publishable if name not in video.posts]
    return found


def _video_for(found: list[OldVideo], platform: str, duration_s: float) -> OldVideo:
    """The video this post belongs to: one of the same length not yet seen on this platform, or a new one."""
    for video in found:
        if platform not in video.posts and abs(video.duration_s - duration_s) <= DURATION_TOLERANCE_S:
            return video
    found.append(video := OldVideo(duration_s))
    return video


def fetch(ctx: Context, platform: str, account: str, remote_id: str, dest: Path) -> Path:
    """Download one's own video from a platform: the fallback when there is no master. Lower quality."""
    adapter = ctx.platform(platform)
    if not isinstance(adapter, SupportsDownload):
        raise NotReady(f"{platform} does not let its API download your videos: use your master file")
    path = adapter.download(account, remote_id, dest)
    if path is None:
        raise NotReady(f"{platform} withholds this video's file (often licensed music): use your master file")
    return path
