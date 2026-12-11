"""What each command does, minus reading arguments and printing: the command line and the MCP server both
call these, so a person and an agent get the same checks and the same words."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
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
from ..services.edit import cancel, edit, retry
from ..services.tick import publish_step, tick
from ..store.lock import runner_lock
from ..store.records import TargetRecord
from .show import InputError, draft_lines, options_line, parse_option, parse_when, shown, table, when
from .wiring import writer

Say = Callable[[str, str], str]
"""How a hint names a step, from the command's name and its argument: the command line says the command,
the MCP server says its tool. Hints are built with it, so nothing rewrites text that came from a person."""


def as_command(name: str, arg: str = "") -> str:
    return f"`videochain {name}{' ' + arg if arg else ''}`"


# What to do next, by the state `publish` left the target in.
NEXT: dict[State, Callable[[Say, str], str]] = {
    State.PUBLISHED: lambda say, t: f"It is live; {say('tick', '')} reads it back to check it matches.",
    State.PROCESSING: lambda say, t: f"The platform is still processing it: {say('publish', t)} again in a minute.",
    State.QUEUED: lambda say, t: f"It goes out at its time when {say('tick', '')} runs.",
    State.PAUSED: lambda say, t: f"It continues on its own when {say('tick', '')} runs after the pause.",
    State.UNCERTAIN: lambda say, t: (
        f"It may or may not be live: {say('tick', '')} looks for it, and if it still cannot tell, "
        f"{say('resolve', t)} asks the person."
    ),
    State.MISMATCH: lambda say, t: (
        f"The post differs from what was approved: see {say('show', t)}; the person can keep it with "
        f"{say('accept', t)}."
    ),
    State.FAILED: lambda say, t: f"Fix what the message says, then {say('retry', t)} and approve it again.",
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
    say: Say = as_command,
) -> str:
    """`options` as typed: `platform.name=value`. `file` may come wrapped in quotes: Windows "Copy as path"
    adds them, and people paste it as it is."""
    file = _unquoted(file)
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
        *(
            f"  target {t.id}: {t.platform}, {t.visibility.value}, {state_label(ctx, t)}"
            for t in ctx.targets.for_post(post.id)
        ),
        f"Next: {say('draft', str(post.id))}",
    )


def _unquoted(file: Path) -> Path:
    """The path without the spaces and the pair of quotes a paste can leave around it."""
    text = str(file).strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1].strip()
    return Path(text)


def draft_post(settings: Settings, ctx: Context, post_id: int, say: Say = as_command) -> str:
    chosen = writer(settings)
    written = draft(ctx, post_id, chosen, settings.work_dir)
    how = "taken from the notes" if chosen.author == "person" else f"written by {chosen.author.capitalize()}"
    return _text(
        *(f"Target {target_id}: draft v{d.version} {how}" for target_id, d in written.items()),
        f"Review each with {say('show', 'TARGET')}, then {say('approve', 'TARGET')}.",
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
    author: str = "person",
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
        author=author,
    )
    if after.state is State.APPROVED:
        return f"Target {after.id} is still approved: nothing it publishes changed."
    return _approve_again(after)


def cancel_target(ctx: Context, target_id: int, by: str = "person", say: Say = as_command) -> str:
    after = cancel(ctx, target_id, by)
    if after.state is State.UNCERTAIN:
        return (
            f"Target {after.id} ({after.platform}) is stopped, but part of it had already been sent. "
            f"{say('resolve', str(after.id))} asks the person whether it is on {after.platform}; if it is not, "
            "cancel it then."
        )
    return f"Target {after.id} ({after.platform}) is cancelled: it will not be published."


def retry_target(ctx: Context, target_id: int) -> str:
    return _approve_again(retry(ctx, target_id))


def publish_target(settings: Settings, ctx: Context, target_id: int, say: Say = as_command) -> str:
    """Publishing a target that is already out is not an error: it is answered with where it is, and nothing
    is uploaded again."""
    before = ctx.targets.get(target_id)
    if before.state in (State.VERIFIED, State.MISMATCH):  # a published one still has its read-back to do
        where = before.remote_url or "see it in the platform's app"
        return _text(
            f"Target {before.id} is already published ({state_label(ctx, before)}): {where}",
            "Nothing was uploaded again: each target goes out once.",
        )
    with runner_lock(settings.lock_path):
        after, note = publish_step(ctx, target_id)
    head = f"Target {after.id} is {state_label(ctx, after)}. {after.remote_url or after.last_error or ''}".rstrip()
    nxt = NEXT.get(after.state)
    return _text(head, note, nxt(say, str(after.id)) if nxt else "")


def status_text(settings: Settings, ctx: Context, say: Say = as_command) -> str:
    rows = []
    for post in ctx.posts.all():
        for t in ctx.targets.for_post(post.id):
            draft_ = ctx.targets.draft(t.id)
            note = t.last_error or t.remote_url or ""
            title = (draft_.title or draft_.text)[:30] if draft_ else ""
            rows.append(
                (t.id, post.id, t.platform, state_label(ctx, t), when(t.publish_at, settings.timezone), title, note)
            )
    if not rows:
        return f"Nothing yet. Add a video: {say('add', 'FILE --to local')}"
    return table(("target", "post", "platform", "state", "when", "title", "note"), rows)


def target_text(settings: Settings, ctx: Context, target_id: int) -> str:
    t = ctx.targets.get(target_id)
    draft_ = ctx.targets.draft(t.id)
    lines = [
        f"Target {t.id}: post {t.post_id} on {t.platform} ({t.account_id}), {state_label(ctx, t)}",
        f"  visibility {t.visibility.value}, sound {t.sound.value}, publish {when(t.publish_at, settings.timezone)}",
        f"  options {options_line(t.options)}",
        *([f"  {t.remote_url}"] if t.remote_url else []),
        *([f"  last error: {t.last_error}"] if t.last_error else []),
    ]
    if draft_:
        lines += [f"\nDraft v{draft_.version}", *draft_lines(draft_, 5)]
    lines.append("\nHistory")
    lines += [
        f"  {when(e.at, settings.timezone)}  {e.kind}  {event_note(e.detail)}".rstrip()
        for e in ctx.events.for_target(t.id)
    ]
    return _text(*lines)


NOT_CHECKED = "live, not checked"


def state_label(ctx: Context, target: TargetRecord) -> str:
    """The state as a person should read it. A post the network will not show back (a private TikTok post,
    for one) is live but was compared with nothing, so it is not called verified."""
    if target.state is State.VERIFIED:
        last = next((e for e in reversed(ctx.events.for_target(target.id)) if e.kind == "verified"), None)
        if last is not None and last.detail.get("checked") == []:
            return NOT_CHECKED
    return target.state.value


def _approve_again(after: TargetRecord) -> str:
    return f"Target {after.id} is {after.state.value}. Approve it again before publishing."


def _text(*lines: str) -> str:
    """The lines that say something, one per line."""
    return "\n".join(shown(line, allow="\n\t") for line in lines if line)


def review_screen(ctx: Context, target: TargetRecord, tz: ZoneInfo) -> tuple[str, list[str], list[Problem]]:
    """The digest of exactly what is shown, the lines to show, and what stops it from going out."""
    request = ctx.request_for(target)
    problems = ctx.problems(request, ctx.clock.now())
    caps, draft = ctx.platform(target.platform).capabilities, request.draft
    unsent = [f for f, value in (("title", draft.title), ("tags", draft.tags)) if value and f not in caps.sends]
    lines = [
        f"Publish to {target.platform} ({target.account_id})",
        f"  file:       {shown(str(request.file))}",
        f"  visibility: {request.visibility.value}",
        f"  sound:      {request.sound.value}",
        f"  when:       {when(request.publish_at, tz)}",
        f"  options:    {options_line(request.options)}",
        *draft_lines(draft, 10, caps.sends),
        *([f"  not sent:   {' and '.join(unsent)} ({target.platform} takes only what is shown)"] if unsent else []),
        *(f"  note: {note}" for note in caps.notes),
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


def tick_text(settings: Settings, ctx: Context) -> str:
    """Do everything that is due (scheduled posts whose time came, pauses that ended, read-backs, uncertain
    posts to look for), and say what changed."""
    lines = tick(ctx, settings.lock_path)
    if not lines:
        return "Nothing to do."
    rows = [(ln.target_id, ln.before.value, _now(ctx, ln.target_id, ln.after), ln.note) for ln in lines]
    return table(("target", "was", "now", "note"), rows)


def _now(ctx: Context, target_id: int, after: State | None) -> str:
    if after is None:
        return "-"
    return state_label(ctx, ctx.targets.get(target_id)) if after is State.VERIFIED else after.value
