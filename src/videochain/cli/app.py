"""`videochain`: the entry point. Builds the parser and turns known errors into one plain line."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from .. import __version__
from ..frontend.known import KNOWN, safe_output
from .commands import agents, connect, drafts, library, posts, review, run, setup


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="videochain", description="One finished video, on every platform you use.")
    root.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    root.add_argument("--home", help="settings folder (default: the OS config folder, or $VIDEOCHAIN_HOME)")
    sub = root.add_subparsers(dest="command", required=True, metavar="COMMAND")
    for module in (setup, posts, drafts, review, run, library, connect, agents):
        module.register(sub)
    return root


def main(argv: Sequence[str] | None = None) -> int:
    safe_output()
    args = parser().parse_args(argv)
    try:
        code: int = args.func(args)
    except KNOWN as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("stopped", file=sys.stderr)
        return 130
    return code


if __name__ == "__main__":
    sys.exit(main())
