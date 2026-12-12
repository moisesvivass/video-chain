"""Opening the person's video files. The reading itself is done by PyAV, which carries its own copy of the
ffmpeg libraries, so there is nothing for the person to install."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import av
from av.container import InputContainer
from av.video.stream import VideoStream

from ..domain.paths import shown_path

VIDEO_SUFFIXES = frozenset({".mp4", ".mov", ".m4v", ".webm"})
# Only real video containers. Without this, a playlist renamed to .mp4 would make ffmpeg open what it lists.
_CONTAINERS = {"format_whitelist": "mov,mp4,m4v,matroska,webm"}


class MediaError(RuntimeError):
    pass


def video_path(path: Path) -> Path:
    """An existing video file, as an absolute path."""
    resolved = path.expanduser().resolve()
    if resolved.suffix.lower() not in VIDEO_SUFFIXES:
        allowed = ", ".join(sorted(VIDEO_SUFFIXES))
        raise MediaError(f"{path.name}: not a supported video file ({allowed})")
    if not resolved.is_file():
        raise MediaError(f"{shown_path(path)}: no such file")
    return resolved


@contextmanager
def opened(path: Path) -> Iterator[tuple[InputContainer, VideoStream]]:
    """The file and its first video stream. Whatever goes wrong while it is read is a MediaError."""
    file = video_path(path)
    try:
        # An open file, so nothing in its name can be read as a web address.
        with file.open("rb") as handle, av.open(handle, "r", options=_CONTAINERS) as container:
            if not container.streams.video:
                raise MediaError(f"{file.name}: no video stream")
            yield container, container.streams.video[0]
    except (av.FFmpegError, OSError) as err:
        raise MediaError(f"{file.name} could not be read or prepared: {err.strerror or type(err).__name__}") from None
