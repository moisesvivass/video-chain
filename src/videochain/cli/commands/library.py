"""`catalog` and `fetch`: your old videos, where they are, and where they are missing."""

from __future__ import annotations

import argparse

from ...domain.paths import shown_path
from ...frontend.show import InputError, table
from ...media.probe import probe
from ...services.catalog import catalog, fetch
from ._common import chain_of


def register(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = sub.add_parser("catalog", help="your recent posts on each platform, matched to your masters")
    p.set_defaults(func=catalog_cmd)
    p = sub.add_parser("fetch", help="download one of your posts when you have no master (lower quality)")
    p.add_argument("platform")
    p.add_argument("post_id")
    p.set_defaults(func=fetch_cmd)


def catalog_cmd(args: argparse.Namespace) -> int:
    settings, ctx = chain_of(args)
    accounts = {name: p.account for name, p in settings.platforms.items()}
    videos = catalog(ctx, accounts, settings.masters_dir, probe)
    if not videos:
        print("No posts found on the connected platforms that can list them.")
        return 0
    rows = []
    for v in videos:
        first = next(iter(v.posts.values()))
        label = (first.title or first.text or first.remote_id)[:30]
        master = v.masters[0].name if v.masters else "-"
        rows.append((f"{v.duration_s:.0f} s", label, ", ".join(v.posts), ", ".join(v.missing_on) or "-", master))
    print(table(("length", "video", "on", "missing on", "master"), rows))
    if settings.masters_dir is None:
        print("\nSet masters_dir in your settings to match these with your full-quality files.")
    print("\nTo publish one where it is missing: `videochain add MASTER --to <platforms>`.")
    return 0


def fetch_cmd(args: argparse.Namespace) -> int:
    settings, ctx = chain_of(args)
    platform = settings.platforms.get(args.platform)
    if platform is None:
        raise InputError(f"{args.platform} is not enabled in {shown_path(settings.file)}")
    path = fetch(ctx, args.platform, platform.account, args.post_id, settings.work_dir / "downloads")
    print(f"Downloaded to {shown_path(path)}")
    print("This copy is the platform's re-encoded file, often lower quality than your master.")
    return 0
