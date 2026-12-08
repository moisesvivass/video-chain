"""The protocols other layers implement. Services depend on these, never on a concrete adapter."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Protocol, runtime_checkable

from .models import (
    Capabilities,
    Checkpoint,
    Problem,
    PublishRequest,
    PublishResult,
    ReconcileResult,
    RemotePost,
)


class Clock(Protocol):
    def now(self) -> datetime:
        """The current time, timezone-aware (UTC)."""
        ...


class TokenProvider(Protocol):
    def access_token(self, platform: str, account_id: str) -> str:
        """A valid access token, refreshed if needed. Raises PlatformError(AUTH) when it cannot."""
        ...


class Platform(Protocol):
    name: str
    capabilities: Capabilities

    def validate(self, request: PublishRequest) -> list[Problem]:
        """Platform-specific problems, without any network call."""
        ...

    def publish(
        self, request: PublishRequest, checkpoint: Checkpoint | None, save: Callable[[Checkpoint], None]
    ) -> PublishResult:
        """Upload and publish (or schedule). Called again with the saved checkpoint, it resumes the upload or
        polls a Processing result.

        Contract: call `save` right after every call that creates something on the platform (an upload
        session, a container), before any other call. A TRANSIENT, LIMIT, AUTH or INVALID error means the
        failing call changed nothing, so the chain may resume from the last saved checkpoint; anything that
        may have changed something is UNCERTAIN."""
        ...

    def reconcile(self, request: PublishRequest, checkpoint: Checkpoint | None) -> ReconcileResult:
        """After an uncertain error: is the post there? Never uploads."""
        ...

    def readback(self, remote_id: str) -> RemotePost:
        """The published post as the platform reports it."""
        ...


@runtime_checkable
class SupportsCatalog(Protocol):
    def list_own(self, account_id: str) -> Iterator[RemotePost]:
        """The person's own posts on this platform, newest first."""
        ...


@runtime_checkable
class SupportsDownload(Protocol):
    def download(self, account_id: str, remote_id: str, dest: Path) -> Path | None:
        """Download one's own video file. None when the platform withholds it (licensed audio, for example)."""
        ...
