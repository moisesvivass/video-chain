import threading
from pathlib import Path

import pytest

from videochain.store import lock as lock_module
from videochain.store.lock import Busy, runner_lock, wait_lock


def test_wait_lock_waits_for_the_holder_to_let_go(tmp_path: Path) -> None:
    lock, order = tmp_path / "refresh.lock", []

    def waiter() -> None:
        with wait_lock(lock):
            order.append("waiter")

    with runner_lock(lock):
        thread = threading.Thread(target=waiter)
        thread.start()
        thread.join(0.3)
        order.append("holder done")
    thread.join(15)
    assert order == ["holder done", "waiter"]


def test_wait_lock_gives_up_on_a_stuck_holder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lock_module, "WAIT_S", 0.3)
    path = tmp_path / "refresh.lock"
    with runner_lock(path), pytest.raises(Busy, match="still held"), wait_lock(path):
        pass
