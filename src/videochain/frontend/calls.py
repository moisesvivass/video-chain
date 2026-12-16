"""What each command does, minus reading arguments and printing: the command line and the MCP server both
call these, so a person and an agent get the same checks and the same words."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from ..config.settings import Settings
from ..domain.models import Sound, Visibility
from ..domain.paths import shown_link, shown_path
from ..domain.states import EDITABLE, State
from ..services.add import add
from ..services.context import Context, refuse_oversized
from ..services.draft import draft
from ..services.edit import cancel, edit, retry
from ..services.tick import publish_step, tick
from ..store.lock import runner_lock
from ..store.records import PostRecord, TargetRecord
from .known import KNOWN
from .screen import is_draft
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
    """`options` as typed: `platform.name=value`."""
    names = [n.strip() for n in platforms if n.strip()]
    per_platform: dict[str, dict[str, str]] = {}
    for text in options:
        name, value = parse_option(text)
        platform, dot, key = name.partition(".")
        if not dot or not key:
            raise InputError(f"{name!r}: start the option with its platform, e.g. {'.'.join([*names[:1], name])}")
        per_platform.setdefault(platform, {})[key] = value
    chosen = Visibility(visibility) if visibility else None
    post = _add(settings, ctx, file, names, notes, chosen, at, mute, per_platform)
    return _text(*_added(ctx, post), f"Next: {say('draft', str(post.id))}")


@dataclass(frozen=True)
class NewPost:
    """What an agent asks for on one network: who can see it, and its text when the agent wrote one."""

    network: str
    title: str | None = None
    text: str | None = None
    tags: Sequence[str] | None = None
    visibility: str | None = None
    options: Sequence[str] = ()

    @property
    def written(self) -> bool:
        return (self.title, self.text, self.tags) != (None, None, None)


def add_posts(
    settings: Settings,
    ctx: Context,
    file: Path,
    posts: Sequence[NewPost],
    *,
    notes: str = "",
    at: str | None = None,
    mute: bool = False,
    say: Say = as_command,
) -> str:
    """Add a video with each network's text and settings in one go, for an agent. A network left without a text
    gets one from the notes."""
    posts = [replace(p, network=p.network.strip().lower()) for p in posts]  # "YouTube" is youtube
    names = [p.network for p in posts]
    if twice := sorted({n for n in names if names.count(n) > 1}):
        raise InputError(f"{' and '.join(twice)} is there twice: a video goes to each network once")
    for p in posts:
        refuse_oversized(p.title, p.text, _tags(p.tags))
    post = _add(
        settings,
        ctx,
        file,
        names,
        notes,
        {p.network: Visibility(p.visibility) for p in posts if p.visibility},
        at,
        mute,
        {p.network: dict(parse_option(o.removeprefix(f"{p.network}.")) for o in p.options) for p in posts if p.options},
    )
    targets = {t.platform: t for t in ctx.targets.for_post(post.id) if t.state is not State.CANCELLED}
    said = []
    for p in posts:
        if not p.written:
            continue
        target = targets[p.network]
        if target.state is State.NEW or target.state in EDITABLE:
            edit(ctx, target.id, title=p.title, text=p.text, tags=_tags(p.tags), author="agent")
        else:
            said.append(f"{p.network} already has this video ({state_label(ctx, target)}): its text did not change.")
    if notes and any(t.state is State.NEW for t in ctx.targets.for_post(post.id)):
        try:
            draft(ctx, post.id, writer(settings), settings.work_dir)
        except KNOWN as err:  # the video is added all the same
            said.append(f"No text was written from the notes ({err}).")
    mine = [t for t in ctx.targets.for_post(post.id) if t.platform in names]
    if empty := [str(t.id) for t in mine if t.state is State.NEW]:
        said.append(f"Still without a text: target {', '.join(empty)}. Write it with {say('edit', '')}.")
    elif ready := [str(t.id) for t in mine if t.state is State.DRAFTED]:
        said.append(f"Next: {say('approve', '')} with targets {', '.join(ready)}.")
    return _text(*_added(ctx, post), *said)


def _add(
    settings: Settings,
    ctx: Context,
    file: Path,
    names: Sequence[str],
    notes: str,
    visibility: Visibility | Mapping[str, Visibility] | None,
    at: str | None,
    mute: bool,
    options: Mapping[str, Mapping[str, str]],
) -> PostRecord:
    """`file` may come wrapped in quotes: Windows "Copy as path" adds them, and people paste it as it is."""
    file = _unquoted(file)
    if not names:
        raise InputError("name at least one platform")
    unknown = [n for n in names if n not in settings.platforms]
    if unknown:
        raise InputError(f"connect {' and '.join(unknown)} first: not set up in {shown_path(settings.file)}")
    return add(
        ctx,
        file,
        {n: settings.platforms[n].account for n in names},
        notes=notes,
        visibility=visibility,
        sound=Sound.MUTE if mute else Sound.KEEP,
        work_dir=settings.work_dir,
        publish_at=parse_when(at, settings.timezone) if at else None,
        defaults={n: settings.platforms[n].options for n in names},
        options=options,
    )


def _added(ctx: Context, post: PostRecord) -> list[str]:
    return [
        f"Post {post.id}: {post.source_path.name} ({post.media.duration_s:.0f} s)",
        *(
            f"  target {t.id}: {t.platform}, {t.visibility.value}, {state_label(ctx, t)}"
            for t in ctx.targets.for_post(post.id)
        ),
    ]


def _tags(tags: Sequence[str] | None) -> tuple[str, ...] | None:
    return None if tags is None else tuple(t.strip().lstrip("#") for t in tags if t.strip())


def _unquoted(file: Path) -> Path:
    """The path without the spaces and the pair of quotes a paste can leave around it."""
    text = str(file).strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1].strip()
    return Path(text)


def draft_post(settings: Settings, ctx: Context, post_id: int, say: Say = as_command) -> str:
    chosen = writer(settings)
    written = draft(ctx, post_id, chosen, settings.work_dir)
    kept = [t.id for t in ctx.targets.for_post(post_id) if t.id not in written and t.state in EDITABLE]
    how = "taken from the notes" if chosen.author == "person" else f"written by {chosen.author.capitalize()}"
    return _text(
        *(f"Target {target_id}: draft v{d.version} {how}" for target_id, d in written.items()),
        *(f"Target {target_id}: keeps the text it has; {say('edit', str(target_id))} changes it" for target_id in kept),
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
        tags=_tags(tags),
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


def where_and_why(target: TargetRecord) -> tuple[str | None, ...]:
    """The post's link, or what went wrong; both for a post that is out but not as approved, so a link never
    hides what the platform left out."""
    link = shown_link(target.remote_url) if target.remote_url else None
    if target.state is State.MISMATCH:
        return link, target.last_error
    return (link or target.last_error,)


def publish_target(settings: Settings, ctx: Context, target_id: int, say: Say = as_command) -> str:
    """Publishing a target that is already out is not an error: it is answered with where it is, and nothing
    is uploaded again."""
    before = ctx.targets.get(target_id)
    if before.state in (State.VERIFIED, State.MISMATCH):  # a published one still has its read-back to do
        where = shown_link(before.remote_url) if before.remote_url else "see it in the platform's app"
        return _text(
            f"Target {before.id} is already published ({state_label(ctx, before)}): {where}",
            "Nothing was uploaded again: each target goes out once.",
            _paste(ctx, before),
        )
    with runner_lock(settings.lock_path):
        after, note = publish_step(ctx, target_id)
    head = " ".join(filter(None, (f"Target {after.id} is {state_label(ctx, after)}.", *where_and_why(after))))
    if after.last_advice:  # the next step, in words the agent can pass on as they are
        head = f"{head}\nFor the person: {after.last_advice}"
    nxt = NEXT.get(after.state)
    return _text(head, note, nxt(say, str(after.id)) if nxt else "", _paste(ctx, after))


def _paste(ctx: Context, target: TargetRecord) -> str:
    """For a draft sent to the network's app: its text, which the network would not take, for the person to paste."""
    draft_ = ctx.targets.draft(target.id) if is_draft(target) else None
    if draft_ is None or target.state not in (State.PUBLISHED, State.VERIFIED):
        return ""
    return f"The text to paste in the app (the draft carries none):\n{draft_.text}"


def status_text(settings: Settings, ctx: Context, say: Say = as_command) -> str:
    rows = []
    for post in ctx.posts.all():
        for t in ctx.targets.for_post(post.id):
            draft_ = ctx.targets.draft(t.id)
            note = t.last_error or shown_link(t.remote_url or "")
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
        *([f"  {shown_link(t.remote_url)}"] if t.remote_url else []),
        *([f"  last error: {t.last_error}"] if t.last_error else []),
        *([f"  for the person: {t.last_advice}"] if t.last_advice else []),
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
IN_APP = "sent to the app as a draft"


def state_label(ctx: Context, target: TargetRecord) -> str:
    """The state as a person should read it. A post the network will not show back (a private TikTok post,
    for one) is live but was compared with nothing, so it is not called verified."""
    if target.state in (State.PUBLISHED, State.VERIFIED) and is_draft(target):
        return IN_APP
    if target.state is State.VERIFIED:
        last = next((e for e in reversed(ctx.events.for_target(target.id)) if e.kind == "verified"), None)
        if last is not None and last.detail.get("checked") == []:
            return NOT_CHECKED
    return target.state.value


def _approve_again(after: TargetRecord) -> str:
    return f"Target {after.id} is {after.state.value}. It needs the person's approval before it is published."


def _text(*lines: str) -> str:
    """The lines that say something, one per line."""
    return "\n".join(shown(line, allow="\n\t") for line in lines if line)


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
