"""Setting up from a chat, with no terminal: what is missing and what to do next, and connecting a network.

The person types an app's client ID and secret into the desktop app's own settings form for the extension,
which hands them to this server as environment variables. They never pass through the chat, so the agent
never sees them. The form wins over what was kept before: a client ID there is used over the settings file's,
and a secret there over the keyring's, which keeps it once the platform accepts it."""

from __future__ import annotations

import os
import re
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Literal, get_args

from ..config.settings import ConfigError, Settings, from_text, load, write_template
from ..platforms.registry import KITS
from ..services.context import Refused
from .doctor import checks
from .wiring import sign_in

Network = Literal["youtube", "instagram", "tiktok"]
NETWORKS: tuple[str, ...] = get_args(Network)
"""The networks the extension sets up. Facebook and Pinterest stay on the command line for now."""

TIMEZONE_ENV = "VIDEOCHAIN_TIMEZONE"
GUIDE = "https://github.com/moisesvivass/video-chain/blob/main/docs/setup/{}.md"
_PLAIN = re.compile(r"^[A-Za-z0-9._@:-]{1,200}$")  # written into the settings file: no quotes, no newlines


def setting(env: Mapping[str, str], name: str) -> str:
    """One value from the environment. A desktop app may pass a field the person left empty as the bare
    `${user_config.x}` placeholder: that counts as empty."""
    value = env.get(name, "").strip()
    return "" if value.startswith("${user_config.") else value


def env_name(network: str, what: str) -> str:
    """VIDEOCHAIN_YOUTUBE_CLIENT_ID and the like. Instagram's app is Meta's, so it reads META_."""
    return f"VIDEOCHAIN_{KITS[network].app.upper()}_{what}"


def ensure_settings(home: Path, env: Mapping[str, str]) -> bool:
    """Write the starting settings file if there is none. True when it was just written."""
    try:
        write_template(home, setting(env, TIMEZONE_ENV) or "UTC")
    except ConfigError:
        return False  # already there
    return True


def client_id_for(settings: Settings, network: str, env: Mapping[str, str]) -> str:
    platform = settings.platforms.get(network)
    return setting(env, env_name(network, "CLIENT_ID")) or (platform.client_id if platform else "")


def _missing(network: str, what: str) -> str:
    app = KITS[network].app
    return f"enter the {app} app's {what} in the extension's settings (the guide: {GUIDE.format(app)})"


def setup_text(home: Path, env: Mapping[str, str] = os.environ) -> str:
    """Every check, and for each network the one next step, in words for a person."""
    fresh = ensure_settings(home, env)
    settings = load(home)
    lines = ["video-chain set up: started a new settings folder." if fresh else "video-chain set up:"]
    found = checks(home)
    connected = {c.name for c in found if c.ok}
    lines += [f"  {'ok' if c.ok else 'missing'}  {c.name}: {c.detail}" for c in found if c.name not in KITS]
    for network in NETWORKS:
        if network in connected:
            lines.append(f"  ok  {network}: connected")
        elif client_id_for(settings, network, env):
            lines.append(f"  todo  {network}: ready to connect with the `connect` tool")
        else:
            lines.append(f"  todo  {network}: {_missing(network, 'client ID and secret')}, then connect")
    return "\n".join(lines)


def connect_network(home: Path, network: str, env: Mapping[str, str] = os.environ) -> str:
    """Open the network's sign-in page in the browser, wait for it, and store the tokens. On success the
    network is turned on in the settings file, so `add` can use it right away."""
    if network not in NETWORKS:
        raise Refused(f"the extension connects {', '.join(NETWORKS)}; {network} is set up from the command line")
    ensure_settings(home, env)
    settings = load(home)
    client_id = client_id_for(settings, network, env)
    if not client_id:
        raise Refused(f"no client ID for the {KITS[network].app} app yet: {_missing(network, 'client ID')}")
    given = setting(env, env_name(network, "CLIENT_SECRET"))

    def no_secret() -> str:
        raise Refused(f"no client secret for the {KITS[network].app} app yet: {_missing(network, 'client secret')}")

    platform = settings.platforms.get(network)
    found = sign_in(
        settings,
        network,
        client_id=client_id,
        account=platform.account if platform else network,
        new_secret=(lambda: given) if given else no_secret,
        fresh=bool(given),
    )
    mine = [c for c in found if c.platform == network]
    if not mine:
        raise Refused(f"signed in, but no {network} account came back: check the app's permissions and try again")
    turned_on = platform is None and enable_platform(settings, network, client_id, mine[0].account_id)
    named = ", ".join(f"{c.account_id} {c.label}".strip() for c in mine)
    after = " It is turned on in your settings." if turned_on else ""
    return f"Connected {network}: {named}.{after}"


def enable_platform(settings: Settings, network: str, client_id: str, account: str) -> bool:
    """Add `[platforms.NETWORK]` to a settings file that has none, checked like `load` checks it before it is
    written. True when the table was added."""
    if network in settings.platforms:
        return False
    text = settings.file.read_text(encoding="utf-8")
    if network in tomllib.loads(text).get("platforms", {}):
        raise ConfigError(
            f"you are signed in, but [platforms.{network}] in {settings.file} is turned off: "
            "set `enabled = true` there to publish to it"
        )
    for value in (client_id, account):
        if not _PLAIN.match(value):
            raise ConfigError(f"{value!r} cannot go in the settings file as is: add [platforms.{network}] by hand")
    text = text.rstrip("\n")
    text += f'\n\n[platforms.{network}]\nenabled = true\naccount = "{account}"\nclient_id = "{client_id}"\n'
    from_text(settings.home, settings.file, text)
    settings.file.write_text(text, encoding="utf-8")
    return True
