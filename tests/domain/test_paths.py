"""Paths as a person or an agent sees them: the home folder as ~, so the person's name stays out of what is shared."""

from __future__ import annotations

from pathlib import Path

import pytest

from videochain.domain.paths import shown_link, shown_path

HOME = Path(Path.cwd().anchor, "home", "someone")  # absolute on every system: a file link needs it


def test_a_path_in_the_home_folder_is_written_from_tilde() -> None:
    assert shown_path(HOME / "Videos" / "clip.mp4", HOME) == str(Path("~", "Videos", "clip.mp4"))
    assert shown_path(HOME, HOME) == "~"
    assert shown_path("/home/someone/.config/video-chain/config.toml", HOME).startswith("~")


def test_a_path_outside_the_home_folder_is_written_as_it_is() -> None:
    assert shown_path(Path("/srv/videos/clip.mp4"), HOME) == str(Path("/srv/videos/clip.mp4"))
    assert shown_path(Path("/home/someone-else/clip.mp4"), HOME) == str(Path("/home/someone-else/clip.mp4"))


def test_a_post_exported_on_this_computer_is_named_by_its_path_and_a_web_link_stays_as_it_is() -> None:
    assert shown_link((HOME / "video-chain-exports" / "3" / "video.mp4").as_uri(), HOME) == str(
        Path("~", "video-chain-exports", "3", "video.mp4")
    )
    assert shown_link("https://www.youtube.com/shorts/abc", HOME) == "https://www.youtube.com/shorts/abc"


def test_a_home_reached_through_a_link_is_still_written_from_tilde(tmp_path: Path) -> None:
    real = tmp_path / "data" / "someone"
    (real / "Videos").mkdir(parents=True)
    try:
        (tmp_path / "home").symlink_to(tmp_path / "data")
    except OSError:  # Windows without Developer Mode or admin rights: WinError 1314
        pytest.skip("this account may not make links")
    linked = tmp_path / "home" / "someone"
    assert shown_path(real / "Videos" / "clip.mp4", linked) == str(Path("~", "Videos", "clip.mp4"))


def test_without_a_home_folder_the_path_is_written_as_it_is(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_home(cls: type[Path]) -> Path:
        raise RuntimeError("Could not determine home directory")

    monkeypatch.setattr(Path, "home", classmethod(no_home))
    assert shown_path(Path("/srv/clip.mp4")) == str(Path("/srv/clip.mp4"))


def test_a_post_exported_to_a_network_share_keeps_its_server() -> None:
    assert "nas" in shown_link("file://nas/videos/3/video.mp4", HOME)
