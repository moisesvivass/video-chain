"""Publishing: the only module that calls `Platform.publish`.

Every upload starts here, after the gate, with an intent recorded first. From then on the target holds the
intent until the platform confirms the post, rejects it, or a person resolves it, so an upload is never
started twice for the same approval."""

from __future__ import annotations

from datetime import datetime, timedelta

from ..domain.digest import approval_digest
from ..domain.errors import ErrorKind, PlatformError
from ..domain.gate import Allow, Expired, Refuse, Wait, approval_expires, decide
from ..domain.models import Checkpoint, Found, Processing, Published, PublishRequest
from ..domain.paths import shown_path
from ..domain.states import Event, State
from ..media.probe import file_changed
from ..store.records import TargetRecord
from ..store.targets import Outcome, Step
from .context import Context, HasProblems, Refused

TRANSIENT_PAUSE = timedelta(minutes=15)
LIMIT_PAUSE = timedelta(hours=1)
TOO_OLD = "its approval is too old to act on"
PROCESSING_LIMIT = timedelta(hours=24)
"""How long a platform may say "still processing" before the target asks whether the post is there."""


def publish(ctx: Context, target_id: int) -> TargetRecord:
    """Start the upload of an approved target, or queue it if the chain must wait for its time."""
    target = ctx.targets.get(target_id)
    request = ctx.request_for(target)
    now = ctx.clock.now()
    digest = approval_digest(request)
    decision = decide(
        state=target.state,
        approved_digest=ctx.targets.approved_digest(target_id),
        approved_at=ctx.targets.approved_at(target_id),
        current_digest=digest,
        intent_open=ctx.targets.open_intent(target_id) is not None,
        due_at=ctx.due_at(request),
        publish_at=request.publish_at,
        now=now,
    )
    match decision:
        case Refuse(reason):
            raise Refused(reason)
        case Expired(reason):  # back to drafted, so the person can approve it again
            ctx.targets.apply(target_id, Event.EDIT, now, detail={"approval_expired": True})
            raise Refused(reason)
        case Wait():
            return target if target.state is State.QUEUED else ctx.targets.apply(target_id, Event.QUEUE, now)
        case Allow():
            pass

    outgoing = ctx.outgoing(request)
    if problems := ctx.problems(outgoing, now):
        raise HasProblems(problems)
    if file_changed(request.file, request.file_sha256):
        raise Refused(
            f"{shown_path(request.file)} is not there any more, or changed since it was approved: add the video "
            "again from where it is now"
        )

    ctx.targets.apply(target_id, Event.START, now, digest=digest)
    return _run(ctx, outgoing, checkpoint=None)


def resume(ctx: Context, target_id: int) -> TargetRecord:
    """Continue a target that holds an intent: after a pause, while processing, or after a crash."""
    target = ctx.targets.get(target_id)
    intent = ctx.targets.open_intent(target_id)
    if intent is None:
        raise Refused(f"target {target_id} has no upload in progress")
    now = ctx.clock.now()
    approved_at = ctx.targets.approved_at(target_id)
    expired = approved_at is not None and now >= approval_expires(approved_at, target.publish_at)
    match target.state:
        case State.PAUSED if target.paused_until and target.paused_until > now:
            return target
        case State.PAUSED if expired and not intent.checkpoint:  # nothing was sent: the person looks again
            outcome = Outcome(
                error=f"{TOO_OLD}: approve it again", release_reason="its approval ran out before anything was sent"
            )
            return ctx.targets.apply(target_id, Event.NOT_POSTED, now, outcome=outcome)
        case State.PAUSED | State.PUBLISHING if expired:  # something was sent, weeks ago: never finish it unasked
            return _uncertain(ctx, target_id, TOO_OLD)
        case State.PAUSED:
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
    sending = target.state is not State.PROCESSING  # while processing, every byte was already sent
    if sending and file_changed(request.file, request.file_sha256):
        return _uncertain(
            ctx, target_id, f"{shown_path(request.file)} changed or cannot be read while its upload was open"
        )
    after = _run(ctx, ctx.outgoing(request), checkpoint=intent.checkpoint or None)
    if after.state is State.PROCESSING and now - _sent_at(ctx, target_id) > PROCESSING_LIMIT:
        hours = PROCESSING_LIMIT // timedelta(hours=1)
        return _uncertain(ctx, target_id, f"{target.platform} was still processing it after {hours} hours")
    return after


def _sent_at(ctx: Context, target_id: int) -> datetime:
    """When the upload under way last started or continued after a pause."""
    return max(e.at for e in ctx.events.for_target(target_id) if e.kind in (Event.START, Event.RESUME))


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
    """A person settles an uncertain target: the post's id if it exists, or None to declare nothing was posted.
    The id is looked up first, since nothing can correct a wrong one later."""
    now = ctx.clock.now()
    if remote_id:
        target = ctx.targets.get(target_id)
        try:
            ctx.platform(target.platform).readback(remote_id)
        except PlatformError as err:
            if err.kind is ErrorKind.INVALID:
                raise Refused(f"{target.platform} has no post with that id or link: copy it from the post") from None
            raise Refused(f"could not look for that post on {target.platform} now: {err.reason}") from None
        outcome = Outcome(remote_id=remote_id, remote_url=url)
        return ctx.targets.apply(target_id, Event.FOUND, now, outcome=outcome, detail={"by": "person"})
    outcome = Outcome(release_reason="a person declared nothing was posted")
    return ctx.targets.apply(target_id, Event.NOT_POSTED, now, outcome=outcome, detail={"by": "person"})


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
    live = Outcome(remote_id=result.remote_id, remote_url=result.url)
    if not result.dropped:
        return ctx.targets.apply(target_id, Event.PUBLISHED, now, outcome=live)
    # Live, but not as approved, by the platform's own word; the read-back may not see what was dropped (tags).
    cut = Step(Event.MISMATCH, Outcome(error=result.dropped), {"by": "platform"})
    return ctx.targets.apply_both(target_id, now, Step(Event.PUBLISHED, live), cut)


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
            outcome = Outcome(
                error=err.reason, advice=err.advice or None, release_reason="the platform rejected the request"
            )
            return ctx.targets.apply(target_id, Event.FAIL, now, outcome=outcome)
        case ErrorKind.UNCERTAIN:
            return _uncertain(ctx, target_id, err.reason)


def _pause(ctx: Context, target_id: int, err: PlatformError, now: datetime, until: datetime | None) -> TargetRecord:
    outcome = Outcome(paused_until=until, error=err.reason, advice=err.advice or None)
    return ctx.targets.apply(target_id, Event.PAUSE, now, outcome=outcome, detail={"kind": err.kind})


def _uncertain(ctx: Context, target_id: int, reason: str) -> TargetRecord:
    return ctx.targets.apply(target_id, Event.UNCERTAIN, ctx.clock.now(), outcome=Outcome(error=reason))
