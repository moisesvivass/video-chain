"""Long tool calls that keep going after the tool has answered.

Chat apps stop waiting for a tool after a minute or so (Claude Desktop cuts some calls at about 60 seconds),
while a first sign-in or a large upload can take several minutes. So a long call runs in a background
thread: the tool waits a while for it, answers with the result if it finished, or else says it is still
running. Calling the same tool again later collects the result, or says it is still running, instead of
starting a second copy that would find the sign-in port or the run lock taken.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal


@dataclass
class _Job:
    done: threading.Event = field(default_factory=threading.Event)
    result: str = ""
    error: BaseException | None = None
    ended: float = 0.0


KEEP_RESULT = 300.0
"""Seconds a finished job's answer waits for the next call. Later, that call is a new request, not a follow-up."""


class Jobs:
    """One background job per key (a network to sign in to, a target to publish)."""

    def __init__(self, wait: Callable[[], float], clock: Callable[[], float] = time.monotonic) -> None:
        self._wait = wait  # read on each call, so tests can shorten it
        self._clock = clock
        self._jobs: dict[str, _Job] = {}
        self._lock = threading.Lock()

    def run(self, key: str, work: Callable[[], str], *, running: str, until: float | None = None) -> str:
        """The result of `work` for `key`: a finished job's result, or a new job's if it ends within the wait.
        Otherwise `running`, and the job goes on. Errors from the job are raised here, once. `until` is the
        `deadline` several jobs of one call share."""
        job = self._job(key, work, keep=KEEP_RESULT)
        if not job.done.wait(max(0.0, (self.deadline() if until is None else until) - self._clock())):
            return running
        with self._lock:
            if self._jobs.get(key) is job:
                del self._jobs[key]
        if job.error is not None:
            raise job.error
        return job.result

    def failed(self, key: str) -> bool:
        """Whether the last job for `key` ended in an error nobody collected yet."""
        with self._lock:
            job = self._jobs.get(key)
            return job is not None and job.done.is_set() and job.error is not None

    def peek(self, key: str) -> tuple[Literal["running", "done", "failed"], str] | None:
        """How the job for `key` stands, without collecting it: ("running", ""), ("done", its answer) or
        ("failed", what went wrong), or None if there is none. The tool that started it still gets its answer."""
        with self._lock:
            job = self._jobs.get(key)
        if job is None:
            return None
        if not job.done.is_set():
            return "running", ""
        return ("failed", str(job.error)) if job.error is not None else ("done", job.result)

    def deadline(self) -> float:
        """When a call that starts now has to answer."""
        return self._clock() + self._wait()

    def start(self, key: str, work: Callable[[], str]) -> None:
        """Start `work` for `key` without waiting, unless it is running. An older answer nobody read gives way
        to the new one: it is about a moment that has passed."""
        self._job(key, work, keep=0)

    def _job(self, key: str, work: Callable[[], str], *, keep: float) -> _Job:
        """The job for `key`: the one running, the one that ended within `keep` seconds, or a new one."""
        with self._lock:
            job = self._jobs.get(key)
            if job is None or (job.done.is_set() and self._clock() - job.ended >= keep):
                job = self._jobs[key] = _Job()
                threading.Thread(target=self._work, args=(job, work), name=f"job-{key}", daemon=True).start()
            return job

    def _work(self, job: _Job, work: Callable[[], str]) -> None:
        try:
            job.result = work()
        except BaseException as err:  # handed to the next call of the tool, which raises it
            job.error = err
        finally:
            job.ended = self._clock()
            job.done.set()
