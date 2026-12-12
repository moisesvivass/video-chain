"""`add`, `status` and `show`: put a video in, see where everything stands."""

from __future__ import annotations

import argparse
from pathlib import Path

from ...domain.models import Visibility
from ...frontend.agenda import agenda_text
from ...frontend.calls import add_video, status_text, target_text
from ...frontend.inbox import videos_folder
from ._common import chain_of


def register(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = sub.add_parser("add", help="add a finished video and the platforms it goes to")
    p.add_argument("file", type=Path)
    p.add_argument("--to", required=True, help="platforms, comma-separated, e.g. youtube,tiktok")
    p.add_argument("--notes", default="", help="what the video is about, in your words")
    p.add_argument(
        "--visibility",
        choices=[v.value for v in Visibility],
        help="who can see it (default: the most private each platform offers; on Instagram that is public)",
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
    p = sub.add_parser("agenda", help="what needs doing: new videos, posts waiting for you, and what went out")
    p.add_argument(
        "--since", default="", help="the number an earlier agenda gave after --since, to see only what ended after it"
    )
    p.set_defaults(func=agenda_cmd)
    p = sub.add_parser("show", help="one target: its draft, settings and history")
    p.add_argument("target", type=int)
    p.set_defaults(func=show)


def add_cmd(args: argparse.Namespace) -> int:
    settings, ctx = chain_of(args)
    text = add_video(
        settings,
        ctx,
        args.file,
        args.to.split(","),
        notes=args.notes,
        visibility=args.visibility,
        at=args.at,
        mute=args.mute,
        options=args.option,
    )
    print(text)
    return 0


def status(args: argparse.Namespace) -> int:
    settings, ctx = chain_of(args)
    print(status_text(settings, ctx))
    return 0


def show(args: argparse.Namespace) -> int:
    settings, ctx = chain_of(args)
    print(target_text(settings, ctx, args.target))
    return 0


def agenda_cmd(args: argparse.Namespace) -> int:
    settings, ctx = chain_of(args)
    print(agenda_text(settings, ctx, videos_folder(), args.since))
    return 0
