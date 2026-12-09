"""`draft` and `edit`: write the text, change it."""

from __future__ import annotations

import argparse
from pathlib import Path

from ...domain.models import Visibility
from ...domain.states import State
from ...services.draft import draft
from ...services.edit import edit, retry
from ..show import parse_option, parse_when
from ..wiring import writer
from ._common import chain_of


def register(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = sub.add_parser("draft", help="write the first drafts for a post (by the writer in your settings)")
    p.add_argument("post", type=int)
    p.set_defaults(func=draft_cmd)
    p = sub.add_parser("edit", help="change a target's draft or settings; any approval is voided")
    p.add_argument("target", type=int)
    p.add_argument("--title")
    p.add_argument("--text")
    p.add_argument("--text-file", type=Path, help="read the text from a file (for long captions)")
    p.add_argument("--tags", help="comma-separated, without #")
    p.add_argument("--visibility", choices=[v.value for v in Visibility])
    p.add_argument("--at", help="new time, YYYY-MM-DD HH:MM in your timezone")
    p.add_argument("--now", action="store_true", help="clear the time: publish when approved")
    p.add_argument("--option", action="append", default=[], metavar="NAME=VALUE", help="set an option (repeatable)")
    p.add_argument("--remove-option", action="append", default=[], metavar="NAME", help="take an option away")
    p.set_defaults(func=edit_cmd)
    p = sub.add_parser("retry", help="try a failed target again, unchanged, after fixing what failed")
    p.add_argument("target", type=int)
    p.set_defaults(func=retry_cmd)


def draft_cmd(args: argparse.Namespace) -> int:
    settings, ctx = chain_of(args)
    chosen = writer(settings)
    written = draft(ctx, args.post, chosen, settings.work_dir)
    who = "you" if chosen.author == "person" else chosen.author.capitalize()
    for target_id, d in written.items():
        print(f"Target {target_id}: draft v{d.version} written by {who}")
    print("Review each with `videochain show TARGET`, then `videochain approve TARGET`.")
    return 0


def edit_cmd(args: argparse.Namespace) -> int:
    settings, ctx = chain_of(args)
    prefix = f"{ctx.targets.get(args.target).platform}."  # `add` names options with their platform; accept it here
    after = edit(
        ctx,
        args.target,
        title=args.title,
        text=args.text_file.read_text(encoding="utf-8") if args.text_file else args.text,
        tags=None if args.tags is None else tuple(t.strip().lstrip("#") for t in args.tags.split(",") if t.strip()),
        visibility=Visibility(args.visibility) if args.visibility else None,
        publish_at=parse_when(args.at, settings.timezone) if args.at else None,
        clear_time=args.now,
        set_options={k.removeprefix(prefix): v for k, v in map(parse_option, args.option)},
        remove_options=tuple(k.removeprefix(prefix) for k in args.remove_option),
    )
    if after.state is State.APPROVED:
        print(f"Target {after.id} is still approved: nothing it publishes changed.")
    else:
        print(f"Target {after.id} is {after.state.value}. Approve it again before publishing.")
    return 0


def retry_cmd(args: argparse.Namespace) -> int:
    _, ctx = chain_of(args)
    after = retry(ctx, args.target)
    print(f"Target {after.id} is {after.state.value}. Approve it again before publishing.")
    return 0
