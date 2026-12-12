"""`connect`: connect a platform account through the browser, or store the Anthropic key."""

from __future__ import annotations

import argparse
import getpass

from ...auth.secrets import open_store
from ...config.settings import Settings
from ...domain.credentials import paste_problem, secret_kind
from ...domain.paths import shown_path
from ...frontend.show import InputError
from ...frontend.wiring import CLAUDE_KEY, sign_in
from ...platforms.registry import KITS
from ._common import settings_of


def register(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = sub.add_parser("connect", help="connect a platform account, or store your Anthropic key")
    p.add_argument("name", help=f"claude, or one of: {', '.join(KITS)}")
    p.add_argument("--new-secret", action="store_true", help="ask for the app's client secret again")
    p.set_defaults(func=connect_cmd)


def connect_cmd(args: argparse.Namespace) -> int:
    settings = settings_of(args)
    if args.name == "claude":
        return _store_claude_key(settings)
    if args.name not in KITS:
        raise InputError(f"unknown platform {args.name!r}: one of {', '.join(KITS)}")
    platform = settings.platforms.get(args.name)
    if platform is None or not platform.client_id:
        raise InputError(f"enable [platforms.{args.name}] with its client_id in {shown_path(settings.file)} first")
    app = KITS[args.name].app
    found = sign_in(
        settings,
        args.name,
        client_id=platform.client_id,
        account=platform.account,
        new_secret=lambda: getpass.getpass(f"{app} app client secret (input hidden): ").strip(),
        fresh=args.new_secret,
    )
    if not found:
        raise InputError("connected, but no account came back: check the app's permissions and try again")
    for c in found:
        print(f"Connected {c.platform} account {c.account_id} {c.label}".rstrip())
    configured = {(name, p.account) for name, p in settings.platforms.items()}
    if any((c.platform, c.account_id) not in configured for c in found):
        print(f"\nPut the account ids you will publish to under `account` in {shown_path(settings.file)}.")
    print("Check with `videochain doctor`.")
    return 0


def _store_claude_key(settings: Settings) -> int:
    key = getpass.getpass("Anthropic API key (input hidden): ").strip()
    if problem := paste_problem(key) or (
        None if secret_kind(key) == "an Anthropic API key" else "Anthropic keys start with sk-ant-"
    ):
        raise InputError(f"that key was not saved: {problem}")
    open_store(settings.home).set(CLAUDE_KEY, key)  # checked by shape only: a draft is the first real use
    print('Stored in your OS keyring. Set writer = "claude" in your settings to use it.')
    return 0
