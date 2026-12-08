import shutil
import subprocess
from pathlib import Path

import pytest

HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def make_clip(path: Path, seconds: float = 3.0, audio: bool = True, size: str = "360x640") -> Path:
    """A tiny vertical test clip made by ffmpeg itself."""
    args = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-f", "lavfi", "-i", f"testsrc=size={size}:rate=30:d={seconds}"]
    if audio:
        args += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:a", "aac", "-shortest"]
    args += ["-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(args, check=True, capture_output=True)  # noqa: S603
    return path


@pytest.fixture
def clip(tmp_path: Path) -> Path:
    if not HAS_FFMPEG:
        pytest.skip("ffmpeg is not installed")
    return make_clip(tmp_path / "clip.mp4")
