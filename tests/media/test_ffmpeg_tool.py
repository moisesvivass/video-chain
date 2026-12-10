"""Finding ffmpeg when PATH does not have it, and running it without the person's credentials."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from videochain.media import ffmpeg
from videochain.media.ffmpeg import MediaError, clean_env, install_dirs, run, tool


def fake_tool(folder: Path, name: str) -> Path:
    """An empty file the system takes for a program."""
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / (f"{name}.exe" if os.name == "nt" else name)
    file.write_bytes(b"")
    file.chmod(0o755)
    return file


def test_windows_looks_where_winget_puts_ffmpeg(tmp_path: Path) -> None:
    winget = tmp_path / "Microsoft" / "WinGet"
    old = winget / "Packages" / "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe" / "ffmpeg-8.0-full_build" / "bin"
    new = winget / "Packages" / "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe" / "ffmpeg-9.0-full_build" / "bin"
    other = winget / "Packages" / "Some.Other_x" / "bin"
    for folder in (old, new, other):
        folder.mkdir(parents=True)
    assert install_dirs({"LOCALAPPDATA": str(tmp_path)}, "win32") == [winget / "Links", new, old]
    assert install_dirs({}, "win32") == []  # no LOCALAPPDATA: nothing to guess from


def test_mac_and_linux_look_in_their_usual_folders() -> None:
    assert install_dirs({}, "darwin") == [Path("/opt/homebrew/bin"), Path("/usr/local/bin")]
    assert install_dirs({}, "linux") == [Path("/usr/bin"), Path("/usr/local/bin")]


def test_ffmpeg_installed_but_not_on_path_is_found(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A desktop app that started before the install, or from the Finder, has a PATH without ffmpeg."""
    installed = fake_tool(tmp_path / "usual", "ffmpeg")
    (tmp_path / "empty").mkdir()
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setattr(ffmpeg, "install_dirs", lambda env, system: [tmp_path / "missing", tmp_path / "usual"])
    assert Path(tool("ffmpeg")) == installed


def test_path_wins_over_the_usual_folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    on_path = fake_tool(tmp_path / "on-path", "ffmpeg")
    fake_tool(tmp_path / "usual", "ffmpeg")
    monkeypatch.setenv("PATH", str(tmp_path / "on-path"))
    monkeypatch.setattr(ffmpeg, "install_dirs", lambda env, system: [tmp_path / "usual"])
    assert Path(tool("ffmpeg")) == on_path


def test_a_missing_ffmpeg_says_how_to_install_it_and_to_restart_the_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(ffmpeg, "install_dirs", lambda env, system: [])
    with pytest.raises(MediaError) as caught:
        tool("ffprobe")
    message = str(caught.value)
    assert message.startswith("ffprobe was not found. Install ffmpeg")
    assert '"winget install Gyan.FFmpeg"' in message and '"brew install ffmpeg"' in message
    assert "then quit the app completely and open it again" in message
    assert "https://github.com/moisesvivass/video-chain/blob/main/docs/setup/ffmpeg.md" in message
    assert "see docs/" not in message  # a repo path is no use to someone who installed the extension


def test_credentials_are_dropped_from_the_environment_ffmpeg_gets() -> None:
    env = {
        "PATH": "/usr/bin",
        "SystemRoot": "C:/Windows",
        "VIDEOCHAIN_HOME": "/home/me/video-chain",
        "VIDEOCHAIN_TIMEZONE": "America/Toronto",
        "VIDEOCHAIN_YOUTUBE_CLIENT_ID": "id",
        "VIDEOCHAIN_YOUTUBE_CLIENT_SECRET": "x",
        "VIDEOCHAIN_META_CLIENT_SECRET": "x",
        "ANTHROPIC_API_KEY": "x",
        "GITHUB_TOKEN": "x",
        "some_secret": "x",
        "KEYBOARD": "us",
    }
    kept = clean_env(env)
    assert set(kept) == {
        "PATH",
        "SystemRoot",
        "VIDEOCHAIN_HOME",
        "VIDEOCHAIN_TIMEZONE",
        "VIDEOCHAIN_YOUTUBE_CLIENT_ID",
        "KEYBOARD",
    }


def test_the_program_that_runs_does_not_inherit_the_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    """A real child process, with Python standing in for ffprobe: it prints the names it was given."""
    monkeypatch.setenv("VIDEOCHAIN_TIKTOK_CLIENT_SECRET", "made-up")
    monkeypatch.setenv("VIDEOCHAIN_TEST_TOKEN", "made-up")
    monkeypatch.setenv("VIDEOCHAIN_TEST_PLAIN", "kept")
    monkeypatch.setattr(ffmpeg, "tool", lambda name: sys.executable)
    names = json.loads(run("ffprobe", ["-c", "import json, os; print(json.dumps(sorted(os.environ)))"]))
    assert "VIDEOCHAIN_TEST_PLAIN" in names
    assert "VIDEOCHAIN_TIKTOK_CLIENT_SECRET" not in names and "VIDEOCHAIN_TEST_TOKEN" not in names
