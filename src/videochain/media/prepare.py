"""The file each platform receives. The source is never modified."""

from __future__ import annotations

from pathlib import Path

from ..domain.models import Sound
from .ffmpeg import run, video_path


def prepare(source: Path, sound: Sound, work_dir: Path, stem: str) -> Path:
    """The source itself when nothing changes; a muted copy (video stream copied, not re-encoded) otherwise."""
    file = video_path(source)
    if sound is Sound.KEEP:
        return file
    work_dir.mkdir(parents=True, exist_ok=True)
    out = (work_dir / f"{stem}.muted{file.suffix.lower()}").resolve()
    run("ffmpeg", ["-y", "-i", str(file), "-map", "0:v:0", "-c:v", "copy", "-an", str(out)])
    return out
