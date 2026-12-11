"""What a video file is: its hash, size, length and sound."""

from __future__ import annotations

import hashlib
from pathlib import Path

import av
from av.container import InputContainer
from av.video.stream import VideoStream

from ..domain.models import MediaInfo
from .files import opened

CHUNK = 1 << 20


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def file_changed(path: Path, sha256: str) -> bool:
    """Whether the file on disk no longer has these bytes, or cannot be read."""
    try:
        return sha256_file(path) != sha256
    except OSError:
        return True


def probe(path: Path) -> MediaInfo:
    with opened(path) as (container, stream):
        length = container.duration / av.time_base if container.duration else 0.0
        if not length and stream.duration and stream.time_base:
            length = float(stream.duration * stream.time_base)
        width, height = stream.codec_context.width, stream.codec_context.height
        if _is_sideways(container, stream):
            width, height = height, width
        return MediaInfo(
            duration_s=length,
            width=width,
            height=height,
            size_bytes=path.expanduser().stat().st_size,
            has_audio=bool(container.streams.audio),
            fps=round(float(stream.average_rate or 0), 3),
        )


def _is_sideways(container: InputContainer, stream: VideoStream) -> bool:
    """Whether the picture is stored on its side and turned when played, as phones do with vertical video."""
    frame = next(container.decode(stream), None)
    return frame is not None and frame.rotation % 180 != 0
