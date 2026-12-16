"""`agents`: the keys that let an agent in the cloud reach video-chain over HTTP (`videochain-mcp --http`)."""

from __future__ import annotations

import argparse

from ...auth.agent_keys import AgentKeyError, AgentKeys
from ...frontend.show import InputError
from ._common import home_of


def register(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = sub.add_parser("agents", help="keys for agents that connect over HTTP (Claude Duet, Muse, Grok...)")
    actions = p.add_subparsers(dest="action", required=True, metavar="ACTION")
    add = actions.add_parser("add", help="make a key for one agent; it is shown once")
    add.add_argument("name", help="a name you recognise, like Duet or Muse")
    add.add_argument(
        "--read-only",
        action="store_true",
        help="it may only look: what is planned and how each post ended. It adds, changes and sends nothing",
    )
    actions.add_parser("list", help="the agents that have a key")
    revoke = actions.add_parser("revoke", help="take an agent's key away")
    revoke.add_argument("name")
    trust = actions.add_parser(
        "trust", help="let the agent's app show you the approval card in its chat, instead of the page"
    )
    trust.add_argument("name")
    trust.add_argument("--off", action="store_true", help="go back to the page on this computer")
    p.set_defaults(func=agents_cmd)


def agents_cmd(args: argparse.Namespace) -> int:
    keys = AgentKeys(home_of(args))
    try:
        if args.action == "add":
            key = keys.add(args.name, read_only=args.read_only)
            print(f"Key for {args.name.strip()} (shown once, copy it now):\n\n  {key}\n")
            if args.read_only:
                print("With it, the agent can only look. It cannot add, change, approve or send anything.")
            print("Paste it in the agent's connector settings as a bearer token (Authorization: Bearer ...).")
            print("Never paste it into a chat. Take it away any time with `videochain agents revoke NAME`.")
        elif args.action == "list":
            listed = keys.list()
            if not listed:
                print("No agent keys yet. Make one with `videochain agents add NAME`.")
            for entry in listed:
                card = ", approves with a card in its chat" if entry.cards else ""
                looks = ", only looks" if entry.read_only else ""
                print(f"{entry.name}  (made {entry.created}{looks}{card})")
        elif args.action == "trust":
            keys.trust(args.name.strip(), not args.off)
            if args.off:
                print(f"{args.name}'s approvals open the page on this computer again.")
            else:
                print(f"{args.name}'s app may now show you the approval card in its chat. Its app shows the card")
                print("and you answer it: give this only to an agent whose app never answers cards by itself.")
                print(f"Undo it any time with `videochain agents trust {args.name} --off`.")
        else:
            keys.revoke(args.name)
            print(f"The key for {args.name} no longer works.")
    except AgentKeyError as err:
        raise InputError(str(err)) from None
    return 0
