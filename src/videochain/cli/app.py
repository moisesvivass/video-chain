"""`videochain`: the entry point. Builds the parser and turns known errors into one plain line."""

from __future__ import annotations

import argparse
import io
import logging
import sys
from collections.abc import Sequence

from .. import __version__
from ..config.settings import ConfigError
from ..domain.errors import PlatformError
from ..domain.states import IllegalTransition
from ..media.ffmpeg import MediaError
from ..recipe.brief import RecipeError
from ..services.context import HasProblems, NotReady, Refused
from ..store.db import NotFound
from ..store.lock import Busy
from ..store.targets import NotEditable
from .commands import connect, drafts, library, posts, review, run, setup
from .show import InputError

KNOWN = (
    ConfigError,
    InputError,
    NotReady,
    Refused,
    HasProblems,
    NotEditable,
    IllegalTransition,
    MediaError,
    RecipeError,
    PlatformError,
    Busy,
    NotFound,
)


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="videochain", description="One finished video, on every platform you use.")
    root.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    root.add_argument("--home", help="settings folder (default: the OS config folder, or $VIDEOCHAIN_HOME)")
    sub = root.add_subparsers(dest="command", required=True, metavar="COMMAND")
    for module in (setup, posts, drafts, review, run, library, connect):
        module.register(sub)
    return root


def _safe_output() -> None:
    """httpx logs every request URL at INFO, so never let it below WARNING; and a console without
    UTF-8 (cp1252 on Windows) must not crash on a caption's emoji."""
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")


def main(argv: Sequence[str] | None = None) -> int:
    _safe_output()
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
