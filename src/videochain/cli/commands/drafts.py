"""`draft` and `edit`: write the text, change it."""

from __future__ import annotations

import argparse
from pathlib import Path

from ...domain.models import Visibility
from ...frontend.calls import cancel_target, draft_post, edit_target, retry_target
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
    p = sub.add_parser("cancel", help="stop a target that has not gone out yet, for good")
    p.add_argument("target", type=int)
    p.set_defaults(func=cancel_cmd)


def draft_cmd(args: argparse.Namespace) -> int:
    settings, ctx = chain_of(args)
    print(draft_post(settings, ctx, args.post))
    return 0


def edit_cmd(args: argparse.Namespace) -> int:
    settings, ctx = chain_of(args)
    text = edit_target(
        settings,
        ctx,
        args.target,
        title=args.title,
        text=args.text_file.read_text(encoding="utf-8") if args.text_file else args.text,
        tags=None if args.tags is None else args.tags.split(","),
        visibility=args.visibility,
        at=args.at,
        now=args.now,
        options=args.option,
        remove_options=args.remove_option,
    )
    print(text)
    return 0


def cancel_cmd(args: argparse.Namespace) -> int:
    _, ctx = chain_of(args)
    print(cancel_target(ctx, args.target))
    return 0


def retry_cmd(args: argparse.Namespace) -> int:
    _, ctx = chain_of(args)
    print(retry_target(ctx, args.target))
    return 0
