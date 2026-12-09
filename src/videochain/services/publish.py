"""Publishing: the only module that calls `Platform.publish`.

Every upload starts here, after the gate, with an intent recorded first. From then on the target holds the
intent until the platform confirms the post, rejects it, or a person resolves it, so an upload is never
started twice for the same approval."""

from __future__ import annotations

import functools
from datetime import datetime, timedelta
from pathlib import Path

from ..domain.digest import approval_digest
from ..domain.errors import ErrorKind, PlatformError
from ..domain.gate import Allow, Refuse, Wait, decide
from ..domain.models import Checkpoint, Found, Processing, Published, PublishRequest
from ..domain.states import Event, State
from ..media.probe import sha256_file
from ..store.records import TargetRecord
from ..store.targets import Outcome
from .context import Context, HasProblems, Refused

TRANSIENT_PAUSE = timedelta(minutes=15)
LIMIT_PAUSE = timedelta(hours=1)


def publish(ctx: Context, target_id: int) -> TargetRecord:
    """Start the upload of an approved target, or queue it if the chain must wait for its time."""
    target = ctx.targets.get(target_id)
    request = ctx.request_for(target)
    now = ctx.clock.now()
    digest = approval_digest(request)
    decision = decide(
        state=target.state,
        approved_digest=ctx.targets.approved_digest(target_id),
        current_digest=digest,
        intent_open=ctx.targets.open_intent(target_id) is not None,
        due_at=ctx.due_at(request),
        now=now,
    )
    match decision:
        case Refuse(reason):
            raise Refused(reason)
        case Wait():
            return target if target.state is State.QUEUED else ctx.targets.apply(target_id, Event.QUEUE, now)
        case Allow():
            pass

    outgoing = ctx.outgoing(request)
    if problems := ctx.problems(outgoing, now):
        raise HasProblems(problems)
    if _file_changed(request):
        raise Refused(f"{request.file} changed or cannot be read since it was approved: prepare and approve it again")

    ctx.targets.apply(target_id, Event.START, now, digest=digest)
    return _run(ctx, outgoing, checkpoint=None)


def resume(ctx: Context, target_id: int) -> TargetRecord:
    """Continue a target that holds an intent: after a pause, while processing, or after a crash."""
    target = ctx.targets.get(target_id)
    intent = ctx.targets.open_intent(target_id)
    if intent is None:
        raise Refused(f"target {target_id} has no upload in progress")
    now = ctx.clock.now()
    match target.state:
        case State.PAUSED:
            if target.paused_until and target.paused_until > now:
                return target
            ctx.targets.apply(target_id, Event.RESUME, now)
        case State.PUBLISHING if not intent.checkpoint:
            # A run died between opening the intent and the platform's first durable answer.
            return _uncertain(ctx, target_id, "the run stopped before the platform answered")
        case State.PUBLISHING | State.PROCESSING:
            pass
        case _:
            raise Refused(f"target {target_id} is {target.state.value}: nothing to resume")
    request = ctx.request_for(target)
    if approval_digest(request) != intent.digest:
        return _uncertain(ctx, target_id, "the target changed while an upload was open")
    if target.state is not State.PROCESSING and _file_changed(request):  # processing: every byte was sent
        return _uncertain(ctx, target_id, f"{request.file} changed or cannot be read while its upload was open")
    return _run(ctx, ctx.outgoing(request), checkpoint=intent.checkpoint or None)


def reconcile(ctx: Context, target_id: int) -> TargetRecord:
    """Ask the platform whether an uncertain post exists. Only a found post moves the target: a post that
    is not found yet may still appear, so releasing the intent is left to a person (`resolve`)."""
    target = ctx.targets.get(target_id)
    if target.state is not State.UNCERTAIN:
        raise Refused(f"target {target_id} is {target.state.value}, not uncertain")
    intent = ctx.targets.open_intent(target_id)
    result = ctx.platform(target.platform).reconcile(ctx.adapter_request(target), intent.checkpoint if intent else None)
    if isinstance(result, Found):
        outcome = Outcome(remote_id=result.remote_id, remote_url=result.url)
        return ctx.targets.apply(target_id, Event.FOUND, ctx.clock.now(), outcome=outcome, detail={"by": "reconcile"})
    return target


def resolve(ctx: Context, target_id: int, *, remote_id: str | None = None, url: str | None = None) -> TargetRecord:
    """A person settles an uncertain target: the post's id if it exists, or None to declare nothing was posted."""
    now = ctx.clock.now()
    if remote_id:
        outcome = Outcome(remote_id=remote_id, remote_url=url)
        return ctx.targets.apply(target_id, Event.FOUND, now, outcome=outcome, detail={"by": "person"})
    outcome = Outcome(release_reason="a person declared nothing was posted")
    return ctx.targets.apply(target_id, Event.NOT_POSTED, now, outcome=outcome, detail={"by": "person"})


def _file_changed(request: PublishRequest) -> bool:
    """Whether the file on disk is no longer the approved one, or cannot be read."""
    try:
        stat = request.file.stat()
        return _hash_of(str(request.file), stat.st_size, stat.st_mtime_ns) != request.file_sha256
    except OSError:
        return True


@functools.lru_cache(maxsize=32)
def _hash_of(path: str, size: int, mtime_ns: int) -> str:
    """A file's hash, once per version of the file (its size and modification time), so a target retried on
    every run, or several targets of one video, do not read the whole file each time."""
    return sha256_file(Path(path))


def _run(ctx: Context, request: PublishRequest, checkpoint: Checkpoint | None) -> TargetRecord:
    """Call the adapter while the target holds its intent, and record what happened."""
    target_id = request.target_id

    def save(progress: Checkpoint) -> None:
        ctx.targets.save_checkpoint(target_id, progress, ctx.clock.now())

    try:
        result = ctx.platform(request.platform).publish(request, checkpoint, save)
    except PlatformError as err:
        return _on_error(ctx, target_id, err)
    except Exception as exc:
        _uncertain(ctx, target_id, f"unexpected {type(exc).__name__} during the upload")
        raise
    now = ctx.clock.now()
    if isinstance(result, Processing):
        return ctx.targets.apply(target_id, Event.PROCESSING, now, detail={"detail": result.detail})
    assert isinstance(result, Published)
    return ctx.targets.apply(
        target_id, Event.PUBLISHED, now, outcome=Outcome(remote_id=result.remote_id, remote_url=result.url)
    )


def _on_error(ctx: Context, target_id: int, err: PlatformError) -> TargetRecord:
    now = ctx.clock.now()
    match err.kind:
        case ErrorKind.TRANSIENT:
            return _pause(ctx, target_id, err, now, now + TRANSIENT_PAUSE)
        case ErrorKind.LIMIT:
            return _pause(ctx, target_id, err, now, err.retry_after or now + LIMIT_PAUSE)
        case ErrorKind.AUTH:
            return _pause(ctx, target_id, err, now, None)  # retried on every run until the person reconnects
        case ErrorKind.INVALID:
            outcome = Outcome(error=err.reason, release_reason="the platform rejected the request")
            return ctx.targets.apply(target_id, Event.FAIL, now, outcome=outcome)
        case ErrorKind.UNCERTAIN:
            return _uncertain(ctx, target_id, err.reason)


def _pause(ctx: Context, target_id: int, err: PlatformError, now: datetime, until: datetime | None) -> TargetRecord:
    outcome = Outcome(paused_until=until, error=err.reason)
    return ctx.targets.apply(target_id, Event.PAUSE, now, outcome=outcome, detail={"kind": err.kind})


def _uncertain(ctx: Context, target_id: int, reason: str) -> TargetRecord:
    return ctx.targets.apply(target_id, Event.UNCERTAIN, ctx.clock.now(), outcome=Outcome(error=reason))
