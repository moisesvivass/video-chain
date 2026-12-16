"""The agenda in words: what an agent working on its own (a routine, a check-in) should do next, and what to
tell the person. Every line names its next step, so the agent does not have to work it out from states."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from itertools import groupby
from pathlib import Path
from zoneinfo import ZoneInfo

from ..config.settings import Settings
from ..domain.paths import shown_link, shown_path
from ..domain.ports import SupportsAccountCheck
from ..domain.states import State
from ..media.probe import sha256_file
from ..services.agenda import Agenda, agenda
from ..services.context import Context
from ..store.devices import DeviceRepo
from ..store.records import TargetRecord
from .calls import IN_APP, NOT_CHECKED, Say, as_command, state_label
from .inbox import videos_in
from .known import KNOWN
from .phone_approval import SERVING
from .screen import NETWORKS, spoken_time
from .show import InputError, shown

SHOWN = 20  # per section: a routine reads this every few hours, so it stays short


SINCE_LIKE = "since must be the number an earlier agenda gave after `since=`, like 1234"
TITLE_SHOWN = 50


def parse_since(text: str, last: int) -> int | None:
    """The cursor an earlier agenda gave: the number of the last event it covered. Empty means everything. A
    number past the latest event is refused: it would hide every ending until then."""
    if not text.strip():
        return None
    if not text.strip().isdigit():
        raise InputError(SINCE_LIKE)
    value = int(text.strip())
    if value > last:
        raise InputError(f"since is past the latest event ({last}): {SINCE_LIKE}")
    return value


def agenda_text(
    settings: Settings,
    ctx: Context,
    folder: Path,
    since: str = "",
    say: Say = as_command,
    fingerprint: Callable[[Path], str] = sha256_file,
    since_as: str = "--since ",
) -> str:
    """`since_as` is how this front end takes the time back: an option on the command line, an argument in a
    tool call."""
    after = parse_since(since, ctx.events.last_id())
    folder_said = shown_path(folder)
    try:
        videos, trouble = videos_in(folder, create=False), ""
    except OSError as err:  # a drive unplugged, a file where the folder should be: the posts still matter
        videos, trouble = (
            [],
            f"The videos folder {folder_said} could not be read ({err.strerror or type(err).__name__}).",
        )
    found = agenda(ctx, videos, fingerprint, after)
    text = render(found, ctx, settings, folder_said, say, since=after is not None, since_as=since_as)
    return f"{trouble}\n\n{text}" if trouble else text


def render(
    found: Agenda, ctx: Context, settings: Settings, folder: str, say: Say, *, since: bool, since_as: str
) -> str:
    tz = settings.timezone
    lines: list[str] = []

    def section(title: str, rows: Iterable[str], listed_by: str = "status") -> None:
        rows = list(rows)
        if rows:
            extra = len(rows) - SHOWN
            more = [f"  ...and {extra} more: {say(listed_by, '')} lists them."] if extra > 0 else []
            lines.extend(["", title, *rows[:SHOWN], *more])

    def name(target: TargetRecord) -> str:
        network = NETWORKS.get(target.platform, target.platform)
        draft = ctx.targets.draft(target.id)
        title = _short((draft.title or draft.text).splitlines()[0]) if draft and (draft.title or draft.text) else ""
        return f"{network} (target {target.id}){f': "{title}"' if title else ''}"

    section(
        f"New videos in {folder}, not added yet. Ask the person what each one is about and where it goes, then "
        f"add it with the text you write ({say('add', '')}):",
        (f"- {shown(path.name)}" for path in found.new_videos),
        listed_by="videos",
    )
    section(
        f"Added, with no text yet. Write it with {say('edit', 'TARGET')}:",
        (f"- {name(t)}, video {_video(ctx, t)}" for t in found.to_write),
    )
    section(
        (
            "Ready, waiting only for the person's yes. They have a paired phone: tell them it waits there, on their "
            "phone's video-chain page, and they approve it whenever they like. Do not open the computer's page."
            if SERVING.is_set() and DeviceRepo(ctx.posts.db).paired()
            else "Ready, waiting only for the person's yes. Tell them, and when they are there to answer, ask for "
            f"it for all of one video's targets at once ({say('approve', '')}), leaving out any marked fix first: "
            "one of those stops the whole request. If nobody is there, do not open the page: it waits for them on "
            "their computer for an hour only."
        ),
        (
            f"- Video {_video(ctx, group[0])}: " + "; ".join(name(t) + _fix_first(ctx, t, say) for t in group)
            for group in _by_post(found.to_approve)
        ),
    )
    section(
        "Approved, going out by themselves:",
        (f"- {name(t)}: {spoken_time(t.publish_at, tz) if t.publish_at else 'at the next send'}" for t in found.coming),
    )
    section(
        "On their way (nothing to do, look again later):",
        (f"- {name(t)}: {_working(t, tz)}" for t in found.working),
    )
    section(
        "Only the person can settle these. Tell them, with the one step for each:",
        (f"- {name(t)}: {_person_step(t, say)}" for t in found.needs_person),
    )
    section(
        "Ended since you last looked:" if since else "Ended:",
        (f"- {name(t)}: {_ended(ctx, t, say)}" for t in found.ended),
    )
    if not lines:
        lines.append(f"Nothing to do: no new videos in {folder}, and no post waits for anything.")
    as_of = spoken_time(found.as_of, tz)
    lines += ["", f"As of {as_of}. Next time pass {since_as}{found.cursor} to hear only what ended after this."]
    return "\n".join(lines).strip()


def _short(text: str) -> str:
    """A title cut at a word, never in the middle of one."""
    if len(text) <= TITLE_SHOWN:
        return shown(text)
    cut = text[:TITLE_SHOWN].rsplit(" ", 1)[0] if " " in text[:TITLE_SHOWN] else text[:TITLE_SHOWN]
    return shown(cut.rstrip(" ,.;:-")) + "…"


def _by_post(targets: Iterable[TargetRecord]) -> list[list[TargetRecord]]:
    ordered = sorted(targets, key=lambda t: (t.post_id, t.id))
    return [list(group) for _, group in groupby(ordered, key=lambda t: t.post_id)]


def _fix_first(ctx: Context, target: TargetRecord, say: Say) -> str:
    """What stops a post from being approved, if anything: its own rules, and what the network says about the
    account (a public TikTok account, say), the same checks the approval runs, so the agenda never calls ready
    what the approval will refuse."""
    try:
        request = ctx.request_for(target)
        problems = ctx.problems(request, ctx.clock.now())
        platform = ctx.platform(target.platform)
        if isinstance(platform, SupportsAccountCheck):
            problems = [*problems, *platform.account_problems(request)]
    except KNOWN as err:
        return f" (fix first: {shown(str(err))})"
    if not problems:
        return ""
    said = "; ".join(shown(p.message) for p in problems)
    return f" (fix first, with {say('edit', str(target.id))}: {said})"


def _video(ctx: Context, target: TargetRecord) -> str:
    return shown(ctx.posts.get(target.post_id).source_path.name)


def _working(target: TargetRecord, tz: ZoneInfo) -> str:
    if target.state is State.PAUSED and target.paused_until is not None:
        return f"paused by the network, tries again after {spoken_time(target.paused_until, tz)}"
    return "uploading" if target.state is State.PUBLISHING else "the network is still processing it"


def _person_step(target: TargetRecord, say: Say) -> str:
    network = NETWORKS.get(target.platform, target.platform)
    match target.state:
        case State.UNCERTAIN:
            settle = say("resolve", str(target.id))
            return f"the upload was cut off and it may be live. {say('tick', '')} first, then {settle}"
        case State.MISMATCH:
            return f"it is live but differs from what they approved. {say('accept', str(target.id))} asks them"
        case _:
            sign_in = say("connect", target.platform)
            return f"the {network} sign-in ran out. The person signs in again on their computer ({sign_in})"


def _ended(ctx: Context, target: TargetRecord, say: Say) -> str:
    if target.state is State.FAILED:
        reason = shown(target.last_error or "the network refused it").rstrip(".")
        return f"failed: {reason}. {say('retry', str(target.id))} after fixing it"
    label = state_label(ctx, target)
    link = f", {shown(shown_link(target.remote_url))}" if target.remote_url else ""
    if label == NOT_CHECKED:
        return f"{label}{link} (the network does not show it back; ask the person to look at it there)"
    if label == IN_APP:
        return f"{label}{link} (the person finishes and posts it in the app)"
    return f"{label}{link}"
