"""The one place that runs ffmpeg and ffprobe: argument lists only, never a shell, never stdin."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

VIDEO_SUFFIXES = frozenset({".mp4", ".mov", ".m4v", ".webm"})
TIMEOUT_S = 600
GUIDE = "https://github.com/moisesvivass/video-chain/blob/main/docs/setup/ffmpeg.md"
# Environment variables that hold a credential by their name. ffmpeg needs none of them.
_SECRET_NAME = re.compile(r"_(SECRET|TOKEN|KEY)$", re.IGNORECASE)


class MediaError(RuntimeError):
    pass


def install_dirs(env: Mapping[str, str], system: str) -> list[Path]:
    """Where ffmpeg usually lands on this system, for when PATH does not have it. A desktop app keeps the PATH
    it started with (Windows), or never gets the shell's (an app opened from the Finder on macOS), so a
    correct install can still be missing from PATH."""
    if system == "win32":
        local = env.get("LOCALAPPDATA", "")
        if not local:
            return []
        winget = Path(local) / "Microsoft" / "WinGet"
        packages = sorted((winget / "Packages").glob("Gyan.FFmpeg*/**/bin"), reverse=True)  # newest first
        return [winget / "Links", *packages]
    if system == "darwin":
        return [Path("/opt/homebrew/bin"), Path("/usr/local/bin")]
    return [Path("/usr/bin"), Path("/usr/local/bin")]


def tool(name: str) -> str:
    """The full path of ffmpeg or ffprobe: from PATH, else from the usual install folders."""
    path = shutil.which(name)
    if path is None:
        folders = os.pathsep.join(str(folder) for folder in install_dirs(os.environ, sys.platform))
        path = shutil.which(name, path=folders) if folders else None
    if path is None:
        raise MediaError(
            f"{name} was not found. Install ffmpeg (Windows: open Terminal and run "
            '"winget install Gyan.FFmpeg"; Mac: "brew install ffmpeg"), then quit the app completely and open it '
            f"again. Guide: {GUIDE}"
        )
    return path


def clean_env(env: Mapping[str, str]) -> dict[str, str]:
    """The environment ffmpeg runs with: everything except variables named like a credential (the client
    secrets a desktop app hands this process as VIDEOCHAIN_*_SECRET, and any *_SECRET, *_TOKEN or *_KEY)."""
    return {name: value for name, value in env.items() if not _SECRET_NAME.search(name)}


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
        done = subprocess.run(  # noqa: S603
            command, capture_output=True, text=True, timeout=TIMEOUT_S, check=False, env=clean_env(os.environ)
        )
    except subprocess.TimeoutExpired as exc:
        raise MediaError(f"{name} took longer than {TIMEOUT_S} s") from exc
    if done.returncode != 0:
        tail = "\n".join(done.stderr.strip().splitlines()[-3:])
        raise MediaError(f"{name} failed: {tail}")
    return done.stdout
