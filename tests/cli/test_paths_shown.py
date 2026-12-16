"""What the chain says on screens and to agents never names the person through the folders of their home."""

from __future__ import annotations

from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from tests.fake_platform import FakePlatform
from tests.fakes import FixedClock
from tests.services.conftest import approved_target, make_context
from videochain.config.settings import ConfigError, load
from videochain.frontend.doctor import _check, checks
from videochain.frontend.inbox import list_videos, videos_folder
from videochain.frontend.screen import review_screen
from videochain.mcp.server import card_lines
from videochain.services.context import Refused
from videochain.services.publish import publish
from videochain.store.db import Database


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The person's home folder, with a name in it that must never be shown."""
    folder = tmp_path / "someone"
    folder.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: folder))
    return folder


def test_the_videos_list_an_agent_reads_does_not_name_the_person(home: Path) -> None:
    videos = home / "Videos" / "video-chain"
    videos.mkdir(parents=True)
    assert "someone" not in list_videos(videos)
    (videos / "clip.mp4").write_bytes(b"0")
    said = list_videos(videos)
    assert "clip.mp4" in said and "someone" not in said and "~" in said


def test_doctor_and_settings_errors_do_not_name_the_person(home: Path) -> None:
    settings_home = home / ".config" / "video-chain"
    with pytest.raises(ConfigError) as missing:
        load(settings_home)
    assert "someone" not in str(missing.value) and "~" in str(missing.value)
    for check in checks(settings_home):
        assert "someone" not in check.detail


def test_the_review_and_a_refusal_name_the_video_from_tilde(home: Path, tmp_path: Path) -> None:
    video = home / "Videos" / "clip.mp4"
    video.parent.mkdir(parents=True)
    video.write_bytes(b"video bytes")
    ctx = make_context(Database(tmp_path / "chain.db"), FakePlatform(), FixedClock())
    target_id = approved_target(ctx, video)
    shown = review_screen(ctx, ctx.targets.get(target_id), ZoneInfo("UTC"))
    assert "someone" not in shown.file and "someone" not in "\n".join(shown.lines) and "clip.mp4" in shown.file
    video.write_bytes(b"other bytes")
    with pytest.raises(Refused) as refused:
        publish(ctx, target_id)
    assert "someone" not in str(refused.value) and "clip.mp4" in str(refused.value)


def test_the_approval_card_names_a_video_in_the_videos_folder_by_its_name(home: Path, tmp_path: Path) -> None:
    video = videos_folder() / "clip.mp4"
    video.parent.mkdir(parents=True)
    video.write_bytes(b"video bytes")
    ctx = make_context(Database(tmp_path / "chain.db"), FakePlatform(), FixedClock())
    shown = review_screen(ctx, ctx.targets.get(approved_target(ctx, video)), ZoneInfo("UTC"))
    assert "Video: clip.mp4." in card_lines(shown)


def test_a_check_that_fails_on_a_file_does_not_name_the_person(home: Path) -> None:
    def denied() -> str:
        raise PermissionError(13, "Permission denied", str(home / "exports" / ".write-test"))

    found = _check("local", denied)
    assert not found.ok and "someone" not in found.detail and "Permission denied" in found.detail
