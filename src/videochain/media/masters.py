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


def durations(folder: Path, probe: Callable[[Path], MediaInfo]) -> list[tuple[Path, float]]:
    """Every master with its length, probed once."""
    return [(path, probe(path).duration_s) for path in videos(folder)]


def matching(
    masters: list[tuple[Path, float]], duration_s: float, tolerance_s: float = DURATION_TOLERANCE_S
) -> list[Path]:
    """Masters whose length matches a published post's, best match first. A person confirms the pick."""
    close = [(abs(length - duration_s), path) for path, length in masters if abs(length - duration_s) <= tolerance_s]
    return [path for _, path in sorted(close)]


def by_duration(
    folder: Path, duration_s: float, probe: Callable[[Path], MediaInfo], tolerance_s: float = DURATION_TOLERANCE_S
) -> list[Path]:
    return matching(durations(folder, probe), duration_s, tolerance_s)
