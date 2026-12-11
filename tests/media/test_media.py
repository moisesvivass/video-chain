import struct
from pathlib import Path

import av
import pytest

from tests.conftest import make_clip
from videochain.domain.models import Sound
from videochain.media.files import MediaError, video_path
from videochain.media.frames import frames
from videochain.media.masters import by_duration, videos
from videochain.media.prepare import prepare
from videochain.media.probe import probe, sha256_file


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


def test_probe_reads_the_clip(clip: Path) -> None:
    info = probe(clip)
    assert (info.width, info.height, info.has_audio) == (360, 640, True)
    assert info.is_vertical
    assert info.duration_s == pytest.approx(3.0, abs=0.1)
    assert info.fps == pytest.approx(30.0)


def test_keep_uses_the_source_and_mute_removes_audio(clip: Path, tmp_path: Path) -> None:
    assert prepare(clip, Sound.KEEP, tmp_path / "work", "t1") == clip.resolve()
    muted = prepare(clip, Sound.MUTE, tmp_path / "work", "t1")
    assert muted != clip.resolve()
    assert not probe(muted).has_audio
    assert probe(muted).duration_s == pytest.approx(3.0, abs=0.1)


def test_frames_are_spread_over_the_video(clip: Path, tmp_path: Path) -> None:
    out = frames(clip, 3.0, 4, tmp_path / "frames")
    assert len(out) == 4
    assert all(p.read_bytes()[:3] == b"\xff\xd8\xff" for p in out)  # JPEG
    assert len({p.read_bytes() for p in out}) == 4  # four different moments


def test_a_broken_file_is_refused_in_words(tmp_path: Path) -> None:
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a video")
    with pytest.raises(MediaError, match=r"broken\.mp4 could not be read or prepared"):
        probe(broken)


def test_masters_are_matched_by_duration(tmp_path: Path) -> None:
    folder = tmp_path / "masters"
    folder.mkdir()
    short = make_clip(folder / "short.mp4", seconds=2.0, audio=False)
    make_clip(folder / "long.mp4", seconds=5.0, audio=False)
    (folder / "readme.txt").write_text("not a video")
    assert len(list(videos(folder))) == 2
    assert by_duration(folder, 2.1, probe) == [short.resolve()]


def on_its_side(clip: Path) -> Path:
    """The clip marked the way a phone marks a vertical recording: the picture as it is, turned when played."""
    data = bytearray(clip.read_bytes())
    matrix = data.index(b"tkhd") + 4 + 40  # the first track is the video
    data[matrix : matrix + 36] = struct.pack(">9i", 0, 1 << 16, 0, -1 << 16, 0, 0, 0, 0, 1 << 30)
    turned = clip.with_name("phone.mp4")
    turned.write_bytes(data)
    return turned


def test_a_phone_recording_is_measured_muted_and_shown_upright(tmp_path: Path) -> None:
    phone = on_its_side(make_clip(tmp_path / "wide.mp4", size="640x360"))
    muted = prepare(phone, Sound.MUTE, tmp_path / "work", "t1")
    for file in (phone, muted):
        info = probe(file)
        assert (info.width, info.height, info.is_vertical) == (360, 640, True)
    (still,) = frames(phone, 3.0, 1, tmp_path / "frames")
    with av.open(still) as image:
        size = image.streams.video[0].codec_context
        assert size.height > size.width


def test_a_playlist_named_like_a_video_is_not_followed(clip: Path, tmp_path: Path) -> None:
    playlist = tmp_path / "playlist.mp4"
    playlist.write_text(f"ffconcat version 1.0\nfile '{clip.name}'\n")
    with pytest.raises(MediaError, match="could not be read or prepared"):
        probe(playlist)
