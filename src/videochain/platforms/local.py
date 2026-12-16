"""The local platform: "publishes" into a folder, with a JSON sidecar beside each video.

It needs no account and no keys, so the whole chain can be tried end to end before connecting anything.
It is also what the tests drive."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from pathlib import Path

from ..domain.errors import ErrorKind, PlatformError
from ..domain.models import (
    Capabilities,
    Checkpoint,
    Found,
    Limits,
    NotFound,
    Problem,
    Published,
    PublishRequest,
    PublishResult,
    ReconcileResult,
    RemotePost,
    ScheduleWindow,
    Visibility,
)
from ..domain.paths import shown_path

SIDECAR = "post.json"


class LocalPlatform:
    name = "local"
    capabilities = Capabilities(
        sends=frozenset({"title", "text", "tags"}),
        visibilities=frozenset(Visibility),
        native_schedule=ScheduleWindow(min_ahead=timedelta(0), max_ahead=timedelta(days=365)),
        readback_fields=frozenset({"title", "text", "visibility", "publish_at", "duration_s"}),
        limits=Limits(title_max=100, text_max=5000),
        notes=("Writes to the export folder. Nothing leaves this computer.",),
    )

    def __init__(self, export_dir: Path, now: Callable[[], datetime]) -> None:
        self.export_dir, self.now = export_dir, now

    def _folder(self, remote_id: str) -> Path:
        if not remote_id.isdigit():
            raise PlatformError(ErrorKind.INVALID, f"not a local post id: {remote_id!r}")
        return self.export_dir / remote_id

    def validate(self, request: PublishRequest) -> list[Problem]:
        return []

    def account_name(self) -> str:
        return f"the folder {shown_path(self.export_dir)}"

    def declares(self, request: PublishRequest) -> tuple[str, ...]:
        return ()

    def publish(
        self, request: PublishRequest, checkpoint: Checkpoint | None, save: Callable[[Checkpoint], None]
    ) -> PublishResult:
        remote_id = str(request.target_id)
        folder = self._folder(remote_id)
        folder.mkdir(parents=True, exist_ok=True)
        video = folder / f"video{request.file.suffix}"
        partial = video.with_suffix(video.suffix + ".part")
        shutil.copyfile(request.file, partial)
        partial.replace(video)  # the video appears whole or not at all
        save({"copied": video.name})
        sidecar = {
            "remote_id": remote_id,
            "title": request.draft.title,
            "text": request.draft.text,
            "tags": list(request.draft.tags),
            "visibility": request.visibility.value,
            "publish_at": request.publish_at.isoformat() if request.publish_at else None,
            "duration_s": request.media.duration_s,
            "file_sha256": request.file_sha256,
            "exported_at": self.now().isoformat(),
            "video": video.name,
        }
        tmp = folder / (SIDECAR + ".part")
        tmp.write_text(json.dumps(sidecar, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(folder / SIDECAR)
        return Published(remote_id, video.as_uri())

    def reconcile(self, request: PublishRequest, checkpoint: Checkpoint | None) -> ReconcileResult:
        folder = self._folder(str(request.target_id))
        if not (folder / SIDECAR).exists():
            return NotFound()
        post = self.readback(folder.name)
        return Found(post.remote_id, post.url)

    def readback(self, remote_id: str) -> RemotePost:
        folder = self._folder(remote_id)
        if not (folder / SIDECAR).is_file():
            raise PlatformError(ErrorKind.INVALID, f"no exported post {remote_id} in {shown_path(self.export_dir)}")
        data = json.loads((folder / SIDECAR).read_text(encoding="utf-8"))
        return RemotePost(
            remote_id=remote_id,
            url=(folder / data["video"]).as_uri(),
            title=data["title"],
            text=data["text"],
            visibility=Visibility(data["visibility"]),
            publish_at=datetime.fromisoformat(data["publish_at"]) if data["publish_at"] else None,
            duration_s=data["duration_s"],
        )

    def list_own(self, account_id: str) -> Iterator[RemotePost]:
        folders = [f for f in self.export_dir.glob("*") if (f / SIDECAR).exists() and f.name.isdigit()]
        for folder in sorted(folders, key=lambda f: (f / SIDECAR).stat().st_mtime, reverse=True):
            yield self.readback(folder.name)
