"""What a video file is: its hash and what ffprobe reports."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ..domain.models import MediaInfo
from .ffmpeg import MediaError, run, video_path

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
    file = video_path(path)
    out = run("ffprobe", ["-v", "error", "-print_format", "json", "-show_format", "-show_streams", "--", str(file)])
    data = json.loads(out)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise MediaError(f"{file.name}: no video stream")
    return MediaInfo(
        duration_s=float(data.get("format", {}).get("duration") or video.get("duration") or 0.0),
        width=int(video["width"]),
        height=int(video["height"]),
        size_bytes=file.stat().st_size,
        has_audio=any(s.get("codec_type") == "audio" for s in streams),
        fps=_rate(video.get("avg_frame_rate", "0/1")),
    )


def _rate(value: str) -> float:
    num, _, den = value.partition("/")
    try:
        return round(float(num) / float(den or 1), 3)
    except (ValueError, ZeroDivisionError):
        return 0.0
