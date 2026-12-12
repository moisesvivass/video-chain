"""The videos folder: where the person drops finished videos, so an agent that cannot see this computer's
files (one in the cloud, reaching video-chain over HTTP) can still name one by its file name."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from ..media.files import VIDEO_SUFFIXES
from .show import InputError

SHOWN = 50


def videos_folder() -> Path:
    """`VIDEOCHAIN_VIDEOS` if set, else a `video-chain` folder in the person's Videos folder."""
    env = os.environ.get("VIDEOCHAIN_VIDEOS", "").strip()
    return Path(env).expanduser() if env else Path.home() / "Videos" / "video-chain"


def videos_in(folder: Path) -> list[Path]:
    """The video files in the folder, newest first. Makes the folder the first time, so the person finds it."""
    if not folder.is_dir():
        folder.mkdir(parents=True, exist_ok=True)
    return sorted(
        (p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_SUFFIXES),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )


def list_videos(folder: Path) -> str:
    """The videos in the folder, newest first, with name, size and date, for the agent to offer."""
    found = videos_in(folder)
    if not found:
        return f"The videos folder is empty: {folder}\nAsk the person to put the finished video there, then look again."
    lines = [f"Videos in {folder} (newest first); pass the name to `add`:"]
    for path in found[:SHOWN]:
        stat = path.stat()
        when = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M")
        lines.append(f"- {path.name}  ({stat.st_size / 1_000_000:.1f} MB, {when})")
    if len(found) > SHOWN:
        lines.append(f"...and {len(found) - SHOWN} older ones.")
    return "\n".join(lines)


def resolve_video(name: str, folder: Path, *, anywhere: bool = True) -> Path:
    """A full path as given, or a bare file name from the videos folder. A name never leaves the folder, and
    without `anywhere` (an agent over the network) nothing else is taken."""
    given = Path(name.strip().strip('"').strip("'"))
    if given.is_absolute() and anywhere:
        return given
    if given.name != str(given) or given.name in ("", ".", ".."):
        if not anywhere:
            raise InputError("give just the file name of a video in the videos folder, as `videos` lists it")
        raise InputError("give the video's full path, or just its file name from the videos folder")
    return folder / given.name
