"""The desktop extension's entry point: video-chain's MCP server over stdio, as the desktop app starts it."""

import sys
from collections.abc import Sequence
from pathlib import Path

from videochain.mcp.server import main


def arguments(argv: Sequence[str], user_home: Path) -> list[str]:
    """The server's arguments, with the form's default folder when the person has not saved the form: the
    desktop app may then pass the folder empty, or as a `${...}` placeholder it did not fill in."""
    args = list(argv)
    if "--home" in args:
        at = args.index("--home") + 1
        given = args[at].strip() if at < len(args) else ""
        if not given or given.startswith("${"):
            args[at : at + 1] = [str(user_home / "video-chain")]
    return args


if __name__ == "__main__":
    raise SystemExit(main(arguments(sys.argv[1:], Path.home())))
