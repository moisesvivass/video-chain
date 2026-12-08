"""The masters folder: the person's own finished files, the main source of video."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

from ..domain.models import MediaInfo
from .ffmpeg import VIDEO_SUFFIXES

DURATION_TOLERANCE_S = 0.6


def videos(folder: Path) -> Iterator[Path]:
    """Every video file under the folder. Symlinks are not followed out of it."""
    root = folder.expanduser().resolve()
    for path in sorted(root.rglob("*")):
        if path.suffix.lower() in VIDEO_SUFFIXES and path.is_file() and path.resolve().is_relative_to(root):
            yield path


def by_duration(
    folder: Path, duration_s: float, probe: Callable[[Path], MediaInfo], tolerance_s: float = DURATION_TOLERANCE_S
) -> list[Path]:
    """Masters whose length matches a published post's, best match first. A person confirms the pick."""
    found = []
    for path in videos(folder):
        delta = abs(probe(path).duration_s - duration_s)
        if delta <= tolerance_s:
            found.append((delta, path))
    return [path for _, path in sorted(found)]
