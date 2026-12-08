from pathlib import Path

import pytest

from tests.conftest import HAS_FFMPEG, make_clip
from videochain.domain.models import Sound
from videochain.media.ffmpeg import MediaError, video_path
from videochain.media.frames import frames
from videochain.media.masters import by_duration, videos
from videochain.media.prepare import prepare
from videochain.media.probe import probe, sha256_file

needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg is not installed")


def test_sha256_file(tmp_path: Path) -> None:
    file = tmp_path / "a.bin"
    file.write_bytes(b"abc")
    assert sha256_file(file) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_only_video_files_are_accepted(tmp_path: Path) -> None:
    text = tmp_path / "notes.txt"
    text.write_text("x")
    with pytest.raises(MediaError, match="not a supported video file"):
        video_path(text)
    with pytest.raises(MediaError, match="no such file"):
        video_path(tmp_path / "missing.mp4")


def test_a_name_starting_with_a_dash_becomes_an_absolute_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "-y.mp4").write_bytes(b"x")
    monkeypatch.chdir(tmp_path)
    assert video_path(Path("-y.mp4")).is_absolute()


@needs_ffmpeg
def test_probe_reads_the_clip(clip: Path) -> None:
    info = probe(clip)
    assert (info.width, info.height, info.has_audio) == (360, 640, True)
    assert info.is_vertical
    assert info.duration_s == pytest.approx(3.0, abs=0.1)
    assert info.fps == pytest.approx(30.0)


@needs_ffmpeg
def test_keep_uses_the_source_and_mute_removes_audio(clip: Path, tmp_path: Path) -> None:
    assert prepare(clip, Sound.KEEP, tmp_path / "work", "t1") == clip.resolve()
    muted = prepare(clip, Sound.MUTE, tmp_path / "work", "t1")
    assert muted != clip.resolve()
    assert not probe(muted).has_audio
    assert probe(muted).duration_s == pytest.approx(3.0, abs=0.1)


@needs_ffmpeg
def test_frames_are_spread_over_the_video(clip: Path, tmp_path: Path) -> None:
    out = frames(clip, 3.0, 4, tmp_path / "frames")
    assert len(out) == 4
    assert all(p.stat().st_size > 0 for p in out)


@needs_ffmpeg
def test_masters_are_matched_by_duration(tmp_path: Path) -> None:
    folder = tmp_path / "masters"
    folder.mkdir()
    short = make_clip(folder / "short.mp4", seconds=2.0, audio=False)
    make_clip(folder / "long.mp4", seconds=5.0, audio=False)
    (folder / "readme.txt").write_text("not a video")
    assert len(list(videos(folder))) == 2
    assert by_duration(folder, 2.1, probe) == [short.resolve()]
