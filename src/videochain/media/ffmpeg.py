"""The one place that runs ffmpeg and ffprobe: argument lists only, never a shell, never stdin."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

VIDEO_SUFFIXES = frozenset({".mp4", ".mov", ".m4v", ".webm"})
TIMEOUT_S = 600


class MediaError(RuntimeError):
    pass


def tool(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        raise MediaError(f"{name} was not found on PATH: install ffmpeg (see docs/setup/ffmpeg.md)")
    return path


def video_path(path: Path) -> Path:
    """An existing video file, as an absolute path (so a name starting with '-' is never read as an option)."""
    resolved = path.expanduser().resolve()
    if resolved.suffix.lower() not in VIDEO_SUFFIXES:
        allowed = ", ".join(sorted(VIDEO_SUFFIXES))
        raise MediaError(f"{path.name}: not a supported video file ({allowed})")
    if not resolved.is_file():
        raise MediaError(f"{path}: no such file")
    return resolved


def run(name: str, args: list[str]) -> str:
    """Run ffmpeg or ffprobe and return stdout. Raises MediaError with ffmpeg's last lines on failure."""
    command = [tool(name), "-hide_banner", "-nostdin", *args] if name == "ffmpeg" else [tool(name), *args]
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=TIMEOUT_S, check=False)  # noqa: S603
    except subprocess.TimeoutExpired as exc:
        raise MediaError(f"{name} took longer than {TIMEOUT_S} s") from exc
    if done.returncode != 0:
        tail = "\n".join(done.stderr.strip().splitlines()[-3:])
        raise MediaError(f"{name} failed: {tail}")
    return done.stdout
