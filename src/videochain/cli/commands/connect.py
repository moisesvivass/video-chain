"""`connect`: store a platform's tokens (or the Anthropic key) in the OS keyring."""

from __future__ import annotations

import argparse
import getpass

from ...auth.secrets import open_store
from ..show import InputError
from ..wiring import CLAUDE_KEY
from ._common import settings_of


def register(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = sub.add_parser("connect", help="connect a platform account, or store your Anthropic key")
    p.add_argument("name", help="claude, or a platform enabled in your settings")
    p.set_defaults(func=connect)


def connect(args: argparse.Namespace) -> int:
    settings = settings_of(args)
    if args.name != "claude":
        raise InputError(f"connecting {args.name} is not built into this version yet")
    key = getpass.getpass("Anthropic API key (input hidden): ").strip()
    if not key.startswith("sk-ant-"):
        raise InputError("that does not look like an Anthropic key (they start with sk-ant-)")
    open_store(settings.home).set(CLAUDE_KEY, key)
    print('Stored in your OS keyring. Set writer = "claude" in your settings to use it.')
    return 0
