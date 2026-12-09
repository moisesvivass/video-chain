"""`approve`: the one step only a person can take.

It needs an interactive terminal and a code typed by hand, so no script or agent can approve on the
person's behalf by piping "yes" into it. There is no flag to skip this."""

from __future__ import annotations

import argparse
import sys
from zoneinfo import ZoneInfo

from ...domain.digest import approval_digest
from ...domain.models import Problem
from ...services.approve import already_approved, approve
from ...services.context import Context
from ...store.records import TargetRecord
from ..show import InputError, options_line, when
from ._common import chain_of


def register(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = sub.add_parser("approve", help="review exactly what will be published, and approve it")
    p.add_argument("target", type=int)
    p.set_defaults(func=approve_cmd)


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


def approve_cmd(args: argparse.Namespace) -> int:
    settings, ctx = chain_of(args)
    target = ctx.targets.get(args.target)
    if already_approved(target):
        print(f"Target {target.id} is already approved. Publish with `videochain publish {target.id}`.")
        return 0
    digest, lines, problems = review_screen(ctx, target, settings.timezone)
    print("\n".join(lines))
    if problems:
        print("\nFix the problems with `videochain edit` first.")
        return 1
    if not sys.stdin.isatty():
        raise InputError("approving needs a person at an interactive terminal: run this command yourself")
    code = digest[:6].upper()
    typed = input(f"\nType {code} to approve exactly this: ")
    if typed.strip().upper() != code:
        print("Not approved.")
        return 1
    approve(ctx, target.id, shown_digest=digest)
    print(f"Approved. Publish with `videochain publish {target.id}`, or let `videochain tick` do it.")
    return 0
