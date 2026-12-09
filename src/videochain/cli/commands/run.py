"""`publish`, `tick`, `resolve` and `accept`: send approved posts, and settle what needs a person."""

from __future__ import annotations

import argparse

from ...domain.states import State
from ...services.publish import resolve
from ...services.tick import publish_step, tick
from ...services.verify import accept
from ...store.lock import runner_lock
from ..show import table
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
    group.add_argument("--found", metavar="POST_ID", help="the post exists: its id on the platform")
    group.add_argument("--not-posted", action="store_true", help="nothing was posted: it can be approved again")
    p.add_argument("--url", help="the post's address, with --found")
    p.set_defaults(func=resolve_cmd)
    p = sub.add_parser("accept", help="accept a published post that differs from what was approved")
    p.add_argument("target", type=int)
    p.set_defaults(func=accept_cmd)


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


def publish_cmd(args: argparse.Namespace) -> int:
    settings, ctx = chain_of(args)
    with runner_lock(settings.lock_path):
        after, note = publish_step(ctx, args.target)
    print(f"Target {after.id} is {after.state.value}. {after.remote_url or after.last_error or ''}".rstrip())
    for line in (note, NEXT.get(after.state, "").format(target=after.id)):
        if line:
            print(line)
    return 0


def tick_cmd(args: argparse.Namespace) -> int:
    settings, ctx = chain_of(args)
    lines = tick(ctx, settings.lock_path)
    if not lines:
        print("Nothing to do.")
        return 0
    rows = [(ln.target_id, ln.before.value, ln.after.value if ln.after else "-", ln.note) for ln in lines]
    print(table(("target", "was", "now", "note"), rows))
    return 0


def resolve_cmd(args: argparse.Namespace) -> int:
    _, ctx = chain_of(args)
    after = resolve(ctx, args.target, remote_id=args.found, url=args.url)
    print(f"Target {after.id} is {after.state.value}.")
    return 0


def accept_cmd(args: argparse.Namespace) -> int:
    _, ctx = chain_of(args)
    print(f"Target {accept(ctx, args.target).id} is verified.")
    return 0
