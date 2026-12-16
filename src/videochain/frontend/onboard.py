"""Setting up from a chat, with no terminal: what is missing and what to do next, and connecting a network.

The person types an app's client ID and secret into the desktop app's own settings form for the extension,
which hands them to this server as environment variables. They never pass through the chat, so the agent
never sees them. The form wins over what was kept before: a client ID there is used over the settings file's
(and written there once a sign-in with it works), and a secret there over the keyring's, which keeps it once
the platform accepts it."""

from __future__ import annotations

import os
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

from ..auth.secrets import open_store
from ..config.settings import (
    CONFIG_NAME,
    ConfigError,
    Settings,
    from_text,
    load,
    local_zone,
    set_value,
    write_template,
    zone,
)
from ..domain.errors import PlatformError
from ..domain.paths import shown_path
from ..platforms.registry import KITS
from ..services.context import Refused
from .doctor import checks
from .form import TIMEZONE_ENV, client_id_for, env_name, setting
from .show import shown
from .wiring import app_secret_name, chain_for, sign_in

Network = Literal["youtube", "instagram", "tiktok"]
NETWORKS: tuple[str, ...] = get_args(Network)
"""The networks the extension sets up. Facebook and Pinterest stay on the command line for now."""

GUIDE = "https://github.com/moisesvivass/video-chain/blob/main/docs/setup/{}.md"
LABELS: dict[str, tuple[str, str]] = {
    "youtube": ("YouTube: client ID", "YouTube: client secret"),
    "instagram": ("Instagram: Meta app ID", "Instagram: Meta app secret"),
    "tiktok": ("TikTok: client key", "TikTok: client secret"),
}
"""Each network's two fields, named as the extension's settings form titles them, so a message points at a
field the person can see. A test keeps them equal to extension/manifest.json."""
NO_INSTAGRAM = (
    "Signed in, but Meta returned no Instagram account. Check that your Instagram is a professional account "
    "and is linked to the Facebook Page you selected, then connect again."
)
_PLAIN = re.compile(r"^[A-Za-z0-9._@:-]{1,200}$")  # written into the settings file: no quotes, no newlines


def ensure_settings(home: Path, env: Mapping[str, str]) -> bool:
    """Write the starting settings file if there is none, and keep its timezone usable. True when the file
    was just written.

    The form's timezone is free text, so it is checked before it goes anywhere near the file: a name nobody
    knows (`Toronto`, `GMT-5`) is left out and this computer's own is used, as for an empty one. A known one
    wins over the file's, so changing it in the form later works."""
    typed = setting(env, TIMEZONE_ENV)
    wanted = typed if zone(typed) else ""
    if not (home / CONFIG_NAME).exists():
        write_template(home, wanted or local_zone())
        return True
    _keep_timezone_usable(home, wanted)
    return False


def _keep_timezone_usable(home: Path, wanted: str) -> None:
    """Put the form's timezone in the settings file when it differs. A file whose own timezone nobody knows
    (older versions wrote the form's value unchecked) is set to this computer's, since nothing loads until it is fixed.
    A file that cannot be changed safely is left alone: `load` then says what is wrong with it."""
    try:
        current = tomllib.loads((home / CONFIG_NAME).read_text(encoding="utf-8")).get("timezone")
        usable = current is None or (isinstance(current, str) and zone(current) is not None)
        if target := wanted or ("" if usable else local_zone()):
            set_value(home, (), "timezone", target)
    except (tomllib.TOMLDecodeError, ConfigError):
        return


def timezone_note(settings: Settings, env: Mapping[str, str]) -> str | None:
    """What to tell the person when the timezone they typed in the form is not one anybody knows."""
    typed = setting(env, TIMEZONE_ENV)
    if not typed or zone(typed):
        return None
    return (
        f'the timezone "{shown(typed[:60])}" is not one I know, so I am using {settings.timezone}. '
        "Use a name like America/Toronto in the extension's settings."
    )


def _fill_in(network: str, *fields: str) -> str:
    named = " and ".join(f'"{field}"' for field in fields)
    return f"fill in {named} in the extension's settings (the guide: {GUIDE.format(KITS[network].app)})"


def _empty(network: str, field: str) -> Refused:
    return Refused(f'"{field}" is empty: {_fill_in(network, field)}, then connect {network} again')


@dataclass(frozen=True)
class NetworkSetup:
    """Where one network stands: `connected`, `ready` (both keys are there, it only needs signing in) or `todo`,
    with the fields still empty."""

    network: str
    state: Literal["connected", "ready", "todo"]
    empty: tuple[str, ...] = ()


def network_setup(home: Path, env: Mapping[str, str] = os.environ) -> list[NetworkSetup]:
    """Each network the extension sets up, and where it stands. Starts the settings folder the first time."""
    ensure_settings(home, env)
    settings = load(home)
    connected = {c.name for c in checks(home) if c.ok}
    store = open_store(settings.home)
    found = []
    for network in NETWORKS:
        if network in connected:
            found.append(NetworkSetup(network, "connected"))
            continue
        client_id, secret = LABELS[network]
        has_secret = setting(env, env_name(network, "CLIENT_SECRET")) or store.get(app_secret_name(KITS[network]))
        empty = tuple(
            field
            for field, has in ((client_id, client_id_for(settings, network, env)), (secret, has_secret))
            if not has
        )
        found.append(NetworkSetup(network, "todo" if empty else "ready", empty))
    return found


def setup_text(home: Path, env: Mapping[str, str] = os.environ, *, page: bool = False) -> str:
    """Every check, and for each network the one next step, in words for a person. `page` says the setup page
    is open in their browser, where they can paste the keys instead of using the extension's settings."""
    fresh = ensure_settings(home, env)
    settings = load(home)
    lines = ["video-chain set up: started a new settings folder." if fresh else "video-chain set up:"]
    found = checks(home)
    lines += [f"  {'ok' if c.ok else 'missing'}  {c.name}: {c.detail}" for c in found if c.name not in KITS]
    if note := timezone_note(settings, env):
        lines.append(f"  note  timezone: {note}")
    else:
        lines.append(f"  ok  timezone: {settings.timezone}, for scheduled times")
    for network in network_setup(home, env):
        if network.state == "connected":
            lines.append(f"  ok  {network.network}: connected")
        elif network.state == "ready":  # both are there: `connect` will not stop on a missing one
            lines.append(f"  todo  {network.network}: ready to connect with the `connect` tool")
        elif page:
            lines.append(f"  todo  {network.network}: the setup page walks the person through it")
        else:
            lines.append(f"  todo  {network.network}: {_fill_in(network.network, *network.empty)}, then connect")
    return "\n".join(lines)


def connect_network(
    home: Path, network: str, env: Mapping[str, str] = os.environ, typed: tuple[str, str] | None = None
) -> str:
    """Open the network's sign-in page in the browser, wait for it, and store the tokens. On success the
    network is turned on in the settings file, so `add` can use it right away. A client ID that differs from
    the file's (new keys typed in the form) replaces it there, so renewing the tokens uses the same app the
    sign-in did. `typed` is the client ID and secret the person pasted into the setup page: they win over the
    form's, and the secret is kept in the keyring once the network accepts it, like the form's."""
    if network not in NETWORKS:
        raise Refused(f"the extension connects {', '.join(NETWORKS)}; {network} is set up from the command line")
    ensure_settings(home, env)
    settings = load(home)
    typed_id, typed_secret = (value.strip() for value in typed or ("", ""))
    if typed_id and not _PLAIN.match(typed_id):
        raise Refused(f"that {LABELS[network][0].partition(': ')[2]} does not look right: copy it again")
    form_id = setting(env, env_name(network, "CLIENT_ID"))
    if typed_id and form_id and typed_id != form_id:  # renewing the tokens would use the form's, with this secret
        raise Refused(
            f"the extension's settings hold another {LABELS[network][0]}: clear it in Settings > Extensions > "
            "video-chain, quit and reopen the chat app, then connect again"
        )
    client_id = typed_id or client_id_for(settings, network, env)
    if not client_id:
        raise _empty(network, LABELS[network][0])
    given = typed_secret or setting(env, env_name(network, "CLIENT_SECRET"))

    def no_secret() -> str:
        raise _empty(network, LABELS[network][1])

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
        raise Refused(
            NO_INSTAGRAM if network == "instagram" else f"Signed in, but no {network} account came back: connect again."
        )
    ids = [c.account_id for c in mine]
    # The account in use stays, unless this sign-in no longer covers it: then the person chose another one.
    account = platform.account if platform and platform.account in ids else ids[0]
    turned_on = platform is None and enable_platform(settings, network, client_id, account)
    moved = platform is not None and platform.account != account
    if moved and not set_value(home, ("platforms", network), "account", account):
        raise ConfigError(
            f'you are signed in to another account: set `account = "{account}"` for {network} '
            f"in {shown_path(settings.file)}"
        )
    updated = platform is not None and platform.client_id != client_id and _keep_client_id(home, network, client_id)
    after = " It is turned on in your settings." if turned_on else ""
    after += " Its client ID in your settings was updated to the one you signed in with." if updated else ""
    if len(ids) > 1:
        after += (
            f" That sign-in covers {len(ids)} accounts and posts go to this one only. If it is not the one the "
            f"person wants, connect {network} again and tick only the right one on the network's page."
        )
    return f"Connected {network}: {_account_name(home, network) or account}.{after}"


def _account_name(home: Path, network: str) -> str:
    """The account posts now go to, by the name a person knows it by; "" when the network will not say."""
    try:
        with chain_for(load(home)) as ctx:
            return shown(ctx.platform(network).account_name())
    except PlatformError:
        return ""


def _keep_client_id(home: Path, network: str, client_id: str) -> bool:
    """Write the client ID a sign-in just worked with over the settings file's older one. A file that cannot
    be changed safely stays as it is: while the form holds the client ID, it is the one used anyway."""
    try:
        return set_value(home, ("platforms", network), "client_id", client_id)
    except ConfigError:
        return False


def enable_platform(settings: Settings, network: str, client_id: str, account: str) -> bool:
    """Add `[platforms.NETWORK]` to a settings file that has none, checked like `load` checks it before it is
    written. True when the table was added."""
    if network in settings.platforms:
        return False
    text = settings.file.read_text(encoding="utf-8")
    if network in tomllib.loads(text).get("platforms", {}):
        raise ConfigError(
            f"you are signed in, but [platforms.{network}] in {shown_path(settings.file)} is turned off: "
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
