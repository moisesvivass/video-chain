"""Long tool calls that keep going after the tool has answered.

Chat apps stop waiting for a tool after a minute or so (Claude Desktop cuts some calls at about 60 seconds),
while a first sign-in or a large upload can take several minutes. So a long call runs in a background
thread: the tool waits a while for it, answers with the result if it finished, or else says it is still
running. Calling the same tool again later collects the result, or says it is still running, instead of
starting a second copy that would find the sign-in port or the run lock taken.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass
class _Job:
    done: threading.Event = field(default_factory=threading.Event)
    result: str = ""
    error: BaseException | None = None


class Jobs:
    """One background job per key (a network to sign in to, a target to publish)."""

    def __init__(self, wait: Callable[[], float]) -> None:
        self._wait = wait  # read on each call, so tests can shorten it
        self._jobs: dict[str, _Job] = {}
        self._lock = threading.Lock()

    def run(self, key: str, work: Callable[[], str], *, running: str) -> str:
        """The result of `work` for `key`: a finished job's result, or a new job's if it ends within the wait.
        Otherwise `running`, and the job goes on. Errors from the job are raised here, once."""
        with self._lock:
            job = self._jobs.get(key)
            if job is None:
                job = self._jobs[key] = _Job()
                threading.Thread(target=self._work, args=(job, work), name=f"job-{key}", daemon=True).start()
        if not job.done.wait(self._wait()):
            return running
        with self._lock:
            if self._jobs.get(key) is job:
                del self._jobs[key]
        if job.error is not None:
            raise job.error
        return job.result

    @staticmethod
    def _work(job: _Job, work: Callable[[], str]) -> None:
        try:
            job.result = work()
        except BaseException as err:  # handed to the next call of the tool, which raises it
            job.error = err
        finally:
            job.done.set()
