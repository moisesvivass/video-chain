"""`approve`: the step meant for a person.

It needs an interactive terminal and a code typed by hand, so no script or agent can approve on the
person's behalf by piping "yes" into it. There is no flag to skip this. A program that controls a
terminal could still type the code: SECURITY.md says where that line is."""

from __future__ import annotations

import argparse
import sys

from ...frontend.screen import review_screen
from ...frontend.show import InputError
from ...services.approve import already_approved, approve
from ._common import chain_of


def register(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = sub.add_parser("approve", help="review exactly what will be published, and approve it")
    p.add_argument("target", type=int)
    p.set_defaults(func=approve_cmd)


def approve_cmd(args: argparse.Namespace) -> int:
    settings, ctx = chain_of(args)
    target = ctx.targets.get(args.target)
    if already_approved(target):
        print(f"Target {target.id} is already approved. Publish with `videochain publish {target.id}`.")
        return 0
    screen = review_screen(ctx, target, settings.timezone)
    print("\n".join(screen.lines))
    if screen.problems:
        print("\nFix the problems with `videochain edit` first.")
        return 1
    if not sys.stdin.isatty():
        raise InputError("approving needs a person at an interactive terminal: run this command yourself")
    code = screen.digest[:6].upper()
    typed = input(f"\nType {code} to approve exactly this: ")
    if typed.strip().upper() != code:
        print("Not approved.")
        return 1
    approve(ctx, target.id, shown_digest=screen.digest, via="terminal")
    print(f"Approved. Publish with `videochain publish {target.id}`, or let `videochain tick` do it.")
    return 0
