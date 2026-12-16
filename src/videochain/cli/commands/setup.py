"""`init` and `doctor`: get started, and check that everything is in place."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict

from ...config.settings import local_zone, write_template
from ...domain.paths import shown_path
from ...frontend.doctor import checks
from ._common import home_of


def register(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = sub.add_parser("init", help="write a settings file to start from")
    p.add_argument(
        "--timezone", default=local_zone(), help="your timezone, like America/Toronto (default: this computer's)"
    )
    p.set_defaults(func=init)
    p = sub.add_parser("doctor", help="check settings, secrets and each platform")
    p.add_argument("--json", action="store_true", help="machine-readable output, for agents")
    p.set_defaults(func=doctor)


def init(args: argparse.Namespace) -> int:
    path = write_template(home_of(args), args.timezone)
    print(f"Wrote {shown_path(path)}\nOpen it, enable your platforms, then run `videochain doctor`.")
    return 0


def doctor(args: argparse.Namespace) -> int:
    found = checks(home_of(args))
    if args.json:
        print(json.dumps([asdict(c) for c in found], indent=2))
    else:
        for c in found:
            print(f"{'ok ' if c.ok else 'NO '} {c.name:<10} {c.detail}")
    return 0 if all(c.ok for c in found) else 1
