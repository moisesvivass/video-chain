import re
import shutil
import subprocess
from pathlib import Path

import pytest

from videochain.cli.app import main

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


@pytest.fixture
def home(tmp_path: Path) -> Path:
    """A settings folder from `init`, with the local platform exporting under tmp_path."""
    home = tmp_path / "home"
    assert main(["--home", str(home), "init", "--timezone", "America/Toronto"]) == 0
    config = home / "config.toml"
    exports = (tmp_path / "exports").as_posix()
    config.write_text(re.sub(r'export_dir = ".*"', f'export_dir = "{exports}"', config.read_text()), encoding="utf-8")
    return home


@pytest.fixture(autouse=True)
def no_real_browser_or_keyring(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test opens the person's browser or reads their real keyring: a sign-in that reached either would
    use the real accounts on the machine running the tests. A test that needs them patches them itself."""

    def refuse(*_args: object, **_kwargs: object) -> None:
        pytest.fail("a test tried to open the real browser")

    monkeypatch.setattr("webbrowser.open", refuse)
    monkeypatch.setattr("videochain.auth.secrets.keyring_works", lambda: False)  # secrets go to the test's folder
