"""What the desktop extension's settings form hands this process, as environment variables.

The person types each app's client ID and secret into the form; they never pass through the chat. The form
wins over what was kept before, for signing in and for renewing tokens alike: a person who moves to new keys
(TikTok Sandbox to Production, a recreated Google client) changes them in one place."""

from __future__ import annotations

from collections.abc import Mapping

from ..config.settings import Settings
from ..platforms.registry import KITS

TIMEZONE_ENV = "VIDEOCHAIN_TIMEZONE"


def setting(env: Mapping[str, str], name: str) -> str:
    """One value from the environment. A desktop app may pass a field the person left empty as the bare
    `${user_config.x}` placeholder: that counts as empty."""
    value = env.get(name, "").strip()
    return "" if value.startswith("${user_config.") else value


def env_name(network: str, what: str) -> str:
    """VIDEOCHAIN_YOUTUBE_CLIENT_ID and the like. Instagram's app is Meta's, so it reads META_."""
    return f"VIDEOCHAIN_{KITS[network].app.upper()}_{what}"


def client_id_for(settings: Settings, network: str, env: Mapping[str, str]) -> str:
    """The app's client ID: the form's when it has one, else the settings file's."""
    platform = settings.platforms.get(network)
    return setting(env, env_name(network, "CLIENT_ID")) or (platform.client_id if platform else "")
