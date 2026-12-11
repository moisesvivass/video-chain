"""`publish`, `tick`, `resolve` and `accept`: send approved posts, and settle what needs a person."""

from __future__ import annotations

import argparse

from ...frontend.calls import publish_target, tick_text
from ...frontend.found import find_post
from ...services.publish import resolve
from ...services.verify import accept
from ._common import chain_of


def register(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = sub.add_parser("publish", help="publish an approved target now (or queue it), or continue one in progress")
    p.add_argument("target", type=int)
    p.set_defaults(func=publish_cmd)
    p = sub.add_parser("tick", help="do everything that is due: run it by hand or from a scheduler")
    p.set_defaults(func=tick_cmd)
    p = sub.add_parser("resolve", help="settle an uncertain target after checking the platform yourself")
    p.add_argument("target", type=int)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--found", metavar="POST_ID", help="the post exists: its link, or its id on the platform")
    group.add_argument("--not-posted", action="store_true", help="nothing was posted: it can be approved again")
    p.add_argument("--url", help="the post's address, with --found")
    p.set_defaults(func=resolve_cmd)
    p = sub.add_parser("accept", help="accept a published post that differs from what was approved")
    p.add_argument("target", type=int)
    p.set_defaults(func=accept_cmd)


def publish_cmd(args: argparse.Namespace) -> int:
    settings, ctx = chain_of(args)
    print(publish_target(settings, ctx, args.target))
    return 0


def tick_cmd(args: argparse.Namespace) -> int:
    settings, ctx = chain_of(args)
    print(tick_text(settings, ctx))
    return 0


def resolve_cmd(args: argparse.Namespace) -> int:
    _, ctx = chain_of(args)
    found, link = find_post(ctx, args.target, args.found) if args.found is not None else (None, None)
    after = resolve(ctx, args.target, remote_id=found, url=args.url or link)
    print(f"Target {after.id} is {after.state.value}.")
    return 0


def accept_cmd(args: argparse.Namespace) -> int:
    _, ctx = chain_of(args)
    print(f"Target {accept(ctx, args.target).id} is verified.")
    return 0
