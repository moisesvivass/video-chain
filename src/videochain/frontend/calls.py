"""What each command does, minus reading arguments and printing: the command line and the MCP server both
call these, so a person and an agent get the same checks and the same words."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from ..config.settings import Settings
from ..domain.digest import approval_digest
from ..domain.models import Problem, Sound, Visibility
from ..domain.states import State
from ..services.add import add
from ..services.context import Context
from ..services.draft import draft
from ..services.edit import edit, retry
from ..services.tick import publish_step
from ..store.lock import runner_lock
from ..store.records import TargetRecord
from .show import InputError, options_line, parse_option, parse_when, table, when
from .wiring import writer

# What to do next, by the state `publish` left the target in.
NEXT = {
    State.PUBLISHED: "It is live; `videochain tick` will read it back to check it matches what you approved.",
    State.PROCESSING: "The platform is still processing it: run `videochain publish {target}` again in a minute.",
    State.QUEUED: "It goes out at its time when `videochain tick` runs.",
    State.PAUSED: "It continues on its own when `videochain tick` runs after the pause.",
    State.UNCERTAIN: "Check the platform, then settle it with `videochain resolve {target}`.",
    State.MISMATCH: "The post differs from what you approved: see `videochain show {target}`.",
    State.FAILED: "Fix what the message says, then `videochain retry {target}` and approve it again.",
}


def add_video(
    settings: Settings,
    ctx: Context,
    file: Path,
    platforms: Sequence[str],
    *,
    notes: str = "",
    visibility: str | None = None,
    at: str | None = None,
    mute: bool = False,
    options: Sequence[str] = (),
) -> str:
    """`options` as typed: `platform.name=value`."""
    names = [n.strip() for n in platforms if n.strip()]
    if not names:
        raise InputError("name at least one platform")
    unknown = [n for n in names if n not in settings.platforms]
    if unknown:
        raise InputError(f"not enabled in {settings.file}: {', '.join(unknown)}")
    per_platform: dict[str, dict[str, str]] = {}
    for text in options:
        name, value = parse_option(text)
        platform, dot, key = name.partition(".")
        if not dot or not key:
            raise InputError(f"{name!r}: start the option with its platform, e.g. {names[0]}.{name}")
        per_platform.setdefault(platform, {})[key] = value
    post = add(
        ctx,
        file,
        {n: settings.platforms[n].account for n in names},
        notes=notes,
        visibility=Visibility(visibility) if visibility else None,
        sound=Sound.MUTE if mute else Sound.KEEP,
        work_dir=settings.work_dir,
        publish_at=parse_when(at, settings.timezone) if at else None,
        defaults={n: settings.platforms[n].options for n in names},
        options=per_platform,
    )
    return _text(
        f"Post {post.id}: {post.source_path.name} ({post.media.duration_s:.0f} s)",
        *(f"  target {t.id}: {t.platform}, {t.visibility.value}" for t in ctx.targets.for_post(post.id)),
        f"Next: `videochain draft {post.id}`",
    )


def draft_post(settings: Settings, ctx: Context, post_id: int) -> str:
    chosen = writer(settings)
    written = draft(ctx, post_id, chosen, settings.work_dir)
    who = "you" if chosen.author == "person" else chosen.author.capitalize()
    return _text(
        *(f"Target {target_id}: draft v{d.version} written by {who}" for target_id, d in written.items()),
        "Review each with `videochain show TARGET`, then `videochain approve TARGET`.",
    )


def edit_target(
    settings: Settings,
    ctx: Context,
    target_id: int,
    *,
    title: str | None = None,
    text: str | None = None,
    tags: Sequence[str] | None = None,
    visibility: str | None = None,
    at: str | None = None,
    now: bool = False,
    options: Sequence[str] = (),
    remove_options: Sequence[str] = (),
) -> str:
    """`options` as typed: `name=value`, with or without the platform in front."""
    prefix = f"{ctx.targets.get(target_id).platform}."  # `add` names options with their platform; accept it here
    after = edit(
        ctx,
        target_id,
        title=title,
        text=text,
        tags=None if tags is None else tuple(t.strip().lstrip("#") for t in tags if t.strip()),
        visibility=Visibility(visibility) if visibility else None,
        publish_at=parse_when(at, settings.timezone) if at else None,
        clear_time=now,
        set_options={k.removeprefix(prefix): v for k, v in map(parse_option, options)},
        remove_options=tuple(k.removeprefix(prefix) for k in remove_options),
    )
    if after.state is State.APPROVED:
        return f"Target {after.id} is still approved: nothing it publishes changed."
    return _approve_again(after)


def retry_target(ctx: Context, target_id: int) -> str:
    return _approve_again(retry(ctx, target_id))


def publish_target(settings: Settings, ctx: Context, target_id: int) -> str:
    with runner_lock(settings.lock_path):
        after, note = publish_step(ctx, target_id)
    head = f"Target {after.id} is {after.state.value}. {after.remote_url or after.last_error or ''}".rstrip()
    return _text(head, note, NEXT.get(after.state, "").format(target=after.id))


def status_text(settings: Settings, ctx: Context) -> str:
    rows = []
    for post in ctx.posts.all():
        for t in ctx.targets.for_post(post.id):
            draft_ = ctx.targets.draft(t.id)
            note = t.last_error or t.remote_url or ""
            title = (draft_.title or draft_.text)[:30] if draft_ else ""
            rows.append((t.id, post.id, t.platform, t.state.value, when(t.publish_at, settings.timezone), title, note))
    if not rows:
        return "Nothing yet. Add a video: `videochain add FILE --to local`"
    return table(("target", "post", "platform", "state", "when", "title", "note"), rows)


def target_text(settings: Settings, ctx: Context, target_id: int) -> str:
    t = ctx.targets.get(target_id)
    draft_ = ctx.targets.draft(t.id)
    lines = [
        f"Target {t.id}: post {t.post_id} on {t.platform} ({t.account_id}), {t.state.value}",
        f"  visibility {t.visibility.value}, sound {t.sound.value}, publish {when(t.publish_at, settings.timezone)}",
        f"  options {options_line(t.options)}",
        *([f"  {t.remote_url}"] if t.remote_url else []),
        *([f"  last error: {t.last_error}"] if t.last_error else []),
    ]
    if draft_:
        lines += [f"\nDraft v{draft_.version}\n  title: {draft_.title}"]
        lines += [f"  tags:  {', '.join(draft_.tags)}"] if draft_.tags else []
        lines += ["  text:", *(f"    {line}" for line in draft_.text.splitlines())]
    lines.append("\nHistory")
    lines += [
        f"  {when(e.at, settings.timezone)}  {e.kind}  {event_note(e.detail)}".rstrip()
        for e in ctx.events.for_target(t.id)
    ]
    return _text(*lines)


def _approve_again(after: TargetRecord) -> str:
    return f"Target {after.id} is {after.state.value}. Approve it again before publishing."


def _text(*lines: str) -> str:
    """The lines that say something, one per line."""
    return "\n".join(line for line in lines if line)


def review_screen(ctx: Context, target: TargetRecord, tz: ZoneInfo) -> tuple[str, list[str], list[Problem]]:
    """The digest of exactly what is shown, the lines to show, and what stops it from going out."""
    request = ctx.request_for(target)
    problems = ctx.problems(request, ctx.clock.now())
    lines = [
        f"Publish to {target.platform} ({target.account_id})",
        f"  file:       {request.file}",
        f"  visibility: {request.visibility.value}",
        f"  sound:      {request.sound.value}",
        f"  when:       {when(request.publish_at, tz)}",
        f"  options:    {options_line(request.options)}",
        f"  title:      {request.draft.title}",
        *([f"  tags:       {', '.join(request.draft.tags)}"] if request.draft.tags else []),
        "  text:",
        *(f"    {line}" for line in request.draft.text.splitlines()),
        *(f"  note: {note}" for note in ctx.platform(target.platform).capabilities.notes),
        *(f"  problem with {p.field}: {p.message}" for p in problems),
    ]
    return approval_digest(request), lines, problems


def event_note(detail: Mapping[str, Any]) -> str:
    """One history line's note: an error, or what a verification compared."""
    if "error" in detail:
        return str(detail["error"])
    if "checked" in detail:
        checked = detail["checked"]
        return (
            f"checked {', '.join(checked)}" if checked else "checked nothing: the platform does not show this post back"
        )
    return ""
