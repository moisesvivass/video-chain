"""One runner at a time: an OS file lock, released by the OS if the process dies."""

from __future__ import annotations

import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

WAIT_S = 30.0  # a refresh is one HTTP call; longer means the holder is stuck
POLL_S = 0.1


class Busy(RuntimeError):
    pass


@contextmanager
def runner_lock(path: Path) -> Iterator[None]:
    """Hold the lock for the duration of the block, or raise Busy at once."""
    with _held(path, 0, "another videochain run is in progress; try again when it ends"):
        yield


@contextmanager
def wait_lock(path: Path) -> Iterator[None]:
    """Hold the lock for the duration of the block, waiting up to WAIT_S for another holder first."""
    with _held(path, WAIT_S, f"{path.name} is still held by another videochain process"):
        yield


@contextmanager
def _held(path: Path, wait_s: float, busy: str) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + wait_s
    with path.open("a+b") as handle:
        while True:
            try:
                _lock(handle.fileno())
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise Busy(busy) from None
                time.sleep(POLL_S)
        try:
            yield
        finally:
            _unlock(handle.fileno())


if sys.platform == "win32":
    import msvcrt

    def _lock(fd: int) -> None:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

    def _unlock(fd: int) -> None:
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _lock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)
