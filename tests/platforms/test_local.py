from __future__ import annotations

from pathlib import Path

import pytest

from tests.factories import NOW, request
from videochain.domain.errors import PlatformError
from videochain.domain.models import Found, NotFound, Published, Visibility
from videochain.domain.ports import Platform, SupportsCatalog
from videochain.platforms.local import LocalPlatform


@pytest.fixture
def local(tmp_path: Path) -> LocalPlatform:
    return LocalPlatform(tmp_path / "exports", now=lambda: NOW)


@pytest.fixture
def video(tmp_path: Path) -> Path:
    path = tmp_path / "source.mp4"
    path.write_bytes(b"not really a video")
    return path


def test_it_is_a_platform_with_a_catalog(local: LocalPlatform) -> None:
    platform: Platform = local
    assert platform.name == "local"
    assert isinstance(local, SupportsCatalog)


def test_publish_copies_the_video_and_writes_the_sidecar(local: LocalPlatform, video: Path) -> None:
    saved: list[object] = []
    req = request(file=video, target_id=7)
    result = local.publish(req, None, saved.append)
    assert isinstance(result, Published) and result.remote_id == "7"
    assert (local.export_dir / "7" / "video.mp4").read_bytes() == video.read_bytes()
    assert saved == [{"copied": "video.mp4"}]
    post = local.readback("7")
    assert (post.title, post.text, post.visibility) == ("A title", "A caption", Visibility.PRIVATE)


def test_publishing_again_overwrites_instead_of_duplicating(local: LocalPlatform, video: Path) -> None:
    req = request(file=video, target_id=7)
    local.publish(req, None, lambda _: None)
    local.publish(req, {"copied": "video.mp4"}, lambda _: None)
    assert [p.name for p in local.export_dir.iterdir()] == ["7"]


def test_reconcile(local: LocalPlatform, video: Path) -> None:
    req = request(file=video, target_id=3)
    assert local.reconcile(req, None) == NotFound()
    local.publish(req, None, lambda _: None)
    assert isinstance(local.reconcile(req, None), Found)


def test_catalog_lists_exported_posts(local: LocalPlatform, video: Path) -> None:
    for target_id in (1, 2):
        local.publish(request(file=video, target_id=target_id), None, lambda _: None)
    assert sorted(p.remote_id for p in local.list_own("me")) == ["1", "2"]


def test_a_remote_id_cannot_escape_the_export_folder(local: LocalPlatform) -> None:
    with pytest.raises(PlatformError, match="not a local post id"):
        local.readback("../secrets")
