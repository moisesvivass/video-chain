"""`add`, `status` and `show`: put a video in, see where everything stands."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from ...domain.models import Sound, Visibility
from ...services.add import add
from ..show import InputError, options_line, parse_option, parse_when, table, when
from ._common import chain_of


def register(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = sub.add_parser("add", help="add a finished video and the platforms it goes to")
    p.add_argument("file", type=Path)
    p.add_argument("--to", required=True, help="platforms, comma-separated, e.g. youtube,tiktok")
    p.add_argument("--notes", default="", help="what the video is about, in your words")
    p.add_argument(
        "--visibility",
        choices=[v.value for v in Visibility],
        help="who can see it (default: the most private each platform offers)",
    )
    p.add_argument("--at", help="when to publish, YYYY-MM-DD HH:MM in your timezone (default: when approved)")
    p.add_argument("--mute", action="store_true", help="remove the video's own sound before uploading")
    p.add_argument(
        "--option",
        action="append",
        default=[],
        metavar="PLATFORM.NAME=VALUE",
        help="an option for one platform, e.g. pinterest.board_id=123 (repeatable; adds to the settings file's)",
    )
    p.set_defaults(func=add_cmd)
    p = sub.add_parser("status", help="every post and where each platform stands")
    p.set_defaults(func=status)
    p = sub.add_parser("show", help="one target: its draft, settings and history")
    p.add_argument("target", type=int)
    p.set_defaults(func=show)


def add_cmd(args: argparse.Namespace) -> int:
    settings, ctx = chain_of(args)
    names = [n.strip() for n in args.to.split(",") if n.strip()]
    unknown = [n for n in names if n not in settings.platforms]
    if unknown:
        raise InputError(f"not enabled in {settings.file}: {', '.join(unknown)}")
    options: dict[str, dict[str, str]] = {}
    for text in args.option:
        name, value = parse_option(text)
        platform, dot, key = name.partition(".")
        if not dot or not key:
            raise InputError(f"{name!r}: start the option with its platform, e.g. {names[0]}.{name}")
        options.setdefault(platform, {})[key] = value
    post = add(
        ctx,
        args.file,
        {n: settings.platforms[n].account for n in names},
        notes=args.notes,
        visibility=Visibility(args.visibility) if args.visibility else None,
        sound=Sound.MUTE if args.mute else Sound.KEEP,
        work_dir=settings.work_dir,
        publish_at=parse_when(args.at, settings.timezone) if args.at else None,
        defaults={n: settings.platforms[n].options for n in names},
        options=options,
    )
    print(f"Post {post.id}: {post.source_path.name} ({post.media.duration_s:.0f} s)")
    for t in ctx.targets.for_post(post.id):
        print(f"  target {t.id}: {t.platform}, {t.visibility.value}")
    print(f"Next: `videochain draft {post.id}`")
    return 0


def status(args: argparse.Namespace) -> int:
    settings, ctx = chain_of(args)
    rows = []
    for post in ctx.posts.all():
        for t in ctx.targets.for_post(post.id):
            draft = ctx.targets.draft(t.id)
            note = t.last_error or t.remote_url or ""
            title = (draft.title or draft.text)[:30] if draft else ""
            rows.append((t.id, post.id, t.platform, t.state.value, when(t.publish_at, settings.timezone), title, note))
    if not rows:
        print("Nothing yet. Add a video: `videochain add FILE --to local`")
        return 0
    print(table(("target", "post", "platform", "state", "when", "title", "note"), rows))
    return 0


def show(args: argparse.Namespace) -> int:
    settings, ctx = chain_of(args)
    t = ctx.targets.get(args.target)
    draft = ctx.targets.draft(t.id)
    print(f"Target {t.id}: post {t.post_id} on {t.platform} ({t.account_id}), {t.state.value}")
    print(f"  visibility {t.visibility.value}, sound {t.sound.value}, publish {when(t.publish_at, settings.timezone)}")
    print(f"  options {options_line(t.options)}")
    if t.remote_url:
        print(f"  {t.remote_url}")
    if t.last_error:
        print(f"  last error: {t.last_error}")
    if draft:
        print(f"\nDraft v{draft.version}\n  title: {draft.title}")
        if draft.tags:
            print(f"  tags:  {', '.join(draft.tags)}")
        print("  text:")
        print("\n".join(f"    {line}" for line in draft.text.splitlines()))
    print("\nHistory")
    for e in ctx.events.for_target(t.id):
        print(f"  {when(e.at, settings.timezone)}  {e.kind}  {event_note(e.detail)}".rstrip())
    return 0


def event_note(detail: dict[str, Any]) -> str:
    """One history line's note: an error, or what a verification compared."""
    if "error" in detail:
        return str(detail["error"])
    if "checked" in detail:
        checked = detail["checked"]
        return (
            f"checked {', '.join(checked)}" if checked else "checked nothing: the platform does not show this post back"
        )
    return ""
