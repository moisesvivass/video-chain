"""Paths as a person or an agent sees them: the home folder as ~, so the person's name stays out of what is shared."""

from __future__ import annotations

from pathlib import Path

from videochain.domain.paths import shown_link, shown_path

HOME = Path("/home/someone")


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
