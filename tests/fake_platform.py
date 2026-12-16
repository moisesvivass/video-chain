"""A platform that remembers everything it was asked to do and fails on command.

`faults` maps a step to the exception raised there, once. `Crash` stands for the process dying: it is a
BaseException, so nothing in the chain catches it, exactly like a power cut."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from videochain.domain.errors import ErrorKind, PlatformError
from videochain.domain.models import (
    Capabilities,
    Checkpoint,
    Found,
    Limits,
    NotFound,
    Problem,
    Processing,
    Published,
    PublishRequest,
    PublishResult,
    ReconcileResult,
    RemotePost,
    Visibility,
)

STEPS = ("before_session", "after_session", "mid_upload", "after_finish")


class Crash(BaseException):
    pass


class FakePlatform:
    name = "fake"
    capabilities = Capabilities(
        visibilities=frozenset(Visibility),
        native_schedule=None,
        readback_fields=frozenset({"title", "text", "visibility"}),
        limits=Limits(title_max=100),
        options=frozenset({"color", "size"}),
    )

    def __init__(self) -> None:
        self.sessions = 0
        self.posts: dict[str, RemotePost] = {}
        self.sent: list[PublishRequest] = []
        self.faults: dict[str, BaseException] = {}
        self.processing_polls = 0
        self.dropped = ""  # what the next Published says the platform left out

    def _at(self, step: str) -> None:
        if (exc := self.faults.pop(step, None)) is not None:
            raise exc

    def validate(self, request: PublishRequest) -> list[Problem]:
        return []

    def account_name(self) -> str:
        return "Fake account"

    def declares(self, request: PublishRequest) -> tuple[str, ...]:
        return ()

    def publish(
        self, request: PublishRequest, checkpoint: Checkpoint | None, save: Callable[[Checkpoint], None]
    ) -> PublishResult:
        self.sent.append(request)
        if checkpoint and "session" in checkpoint:
            session = str(checkpoint["session"])
        else:
            self._at("before_session")
            self.sessions += 1
            session = f"s{self.sessions}"
            self._at("after_session")  # the session exists on the platform; the chain has not saved it
            save({"session": session})
        self._at("mid_upload")
        remote_id = f"{request.target_id}-{session}"
        self.posts[remote_id] = RemotePost(
            remote_id, title=request.draft.title, text=request.draft.text, visibility=request.visibility
        )
        self._at("after_finish")  # posted, but the answer never arrives
        if self.processing_polls:
            self.processing_polls -= 1
            return Processing("encoding")
        return Published(remote_id, f"https://fake.example/{remote_id}", self.dropped)

    def reconcile(self, request: PublishRequest, checkpoint: Checkpoint | None) -> ReconcileResult:
        for remote_id in self.posts:
            if remote_id.startswith(f"{request.target_id}-"):
                return Found(remote_id)
        return NotFound()

    def readback(self, remote_id: str) -> RemotePost:
        self._at("readback")
        if remote_id not in self.posts:
            raise PlatformError(ErrorKind.INVALID, f"no post {remote_id}")
        return self.posts[remote_id]

    def edit_remote(self, remote_id: str, **changes: object) -> None:
        self.posts[remote_id] = replace(self.posts[remote_id], **changes)  # type: ignore[arg-type]

    def posts_for(self, target_id: int) -> int:
        return sum(1 for r in self.posts if r.startswith(f"{target_id}-"))
