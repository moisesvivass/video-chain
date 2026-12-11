import re
from pathlib import Path

import pytest
from scripts import make_clip as clips

from videochain.cli.app import main


def make_clip(path: Path, seconds: float = 3.0, audio: bool = True, size: str = "360x640") -> Path:
    """A tiny vertical test clip."""
    return clips.make_clip(path, seconds, audio, size)


@pytest.fixture
def clip(tmp_path: Path) -> Path:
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
    monkeypatch.setattr("videochain.frontend.approval_page.LOOK_FIRST", 0.0)  # a test reads fast
    monkeypatch.setattr("videochain.auth.secrets.keyring_works", lambda: False)  # secrets go to the test's folder
