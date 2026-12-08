"""Load and validate `config.toml`. Secrets never live here: they are in the OS keyring."""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import platformdirs

KNOWN_PLATFORMS = ("local", "youtube", "tiktok", "instagram", "facebook", "pinterest")
WRITERS = ("manual", "claude")
HOME_ENV = "VIDEOCHAIN_HOME"
CONFIG_NAME = "config.toml"

TEMPLATE = """\
# video-chain settings. Secrets are never written here: `videochain connect` keeps them in your
# operating system's keyring. Paths may use ~ for your home folder.

# Your timezone, used to read and show scheduled times.
timezone = "{timezone}"

# Where the `local` platform writes its exports.
export_dir = "{export_dir}"

# Optional: the folder with your full-quality (1080p) masters. `videochain catalog` matches old
# posts to these files by duration.
# masters_dir = "~/Videos/masters"

# Who writes the first draft: "manual" (your notes) or "claude" (needs `videochain connect claude`).
writer = "manual"

# One table per platform you use. `account` is a label you choose; it ties tokens to this account.
[platforms.local]
enabled = true
account = "me"

# [platforms.youtube]
# enabled = true
# account = "my-channel"
# client_id = "...apps.googleusercontent.com"   # see docs/setup/youtube.md
"""


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class PlatformSettings:
    account: str
    client_id: str = ""


@dataclass(frozen=True)
class Settings:
    home: Path
    timezone: ZoneInfo
    export_dir: Path
    masters_dir: Path | None
    writer: str
    platforms: dict[str, PlatformSettings] = field(default_factory=dict)

    @property
    def db_path(self) -> Path:
        return self.home / "chain.db"

    @property
    def lock_path(self) -> Path:
        return self.home / "run.lock"

    @property
    def refresh_lock_path(self) -> Path:
        return self.home / "refresh.lock"

    @property
    def work_dir(self) -> Path:
        return self.home / "work"

    @property
    def file(self) -> Path:
        return self.home / CONFIG_NAME


def default_home() -> Path:
    """`VIDEOCHAIN_HOME` if set, else the OS's per-user config folder."""
    if env := os.environ.get(HOME_ENV):
        return Path(env).expanduser()
    return platformdirs.user_config_path("video-chain", appauthor=False)


def write_template(home: Path, timezone: str) -> Path:
    path = home / CONFIG_NAME
    if path.exists():
        raise ConfigError(f"{path} already exists: edit it instead")
    home.mkdir(parents=True, exist_ok=True)
    export_dir = (Path.home() / "video-chain-exports").as_posix()
    path.write_text(TEMPLATE.format(timezone=timezone, export_dir=export_dir), encoding="utf-8")
    return path


def load(home: Path) -> Settings:
    path = home / CONFIG_NAME
    if not path.exists():
        raise ConfigError(f"no settings at {path}: run `videochain init`")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path} is not valid TOML: {exc}") from None
    return parse(home, data)


def parse(home: Path, data: dict[str, Any]) -> Settings:
    try:
        timezone = ZoneInfo(str(data.get("timezone", "UTC")))
    except (ZoneInfoNotFoundError, ValueError):
        raise ConfigError(f"unknown timezone {data.get('timezone')!r}: use a name like America/Toronto") from None
    writer = str(data.get("writer", "manual"))
    if writer not in WRITERS:
        raise ConfigError(f"writer must be one of {', '.join(WRITERS)}, not {writer!r}")

    platforms: dict[str, PlatformSettings] = {}
    for name, table in dict(data.get("platforms", {})).items():
        if name not in KNOWN_PLATFORMS:
            raise ConfigError(f"unknown platform {name!r}: known are {', '.join(KNOWN_PLATFORMS)}")
        if not isinstance(table, dict) or not table.get("enabled", False):
            continue
        account = str(table.get("account", "")).strip()
        if not re.fullmatch(r"[\w.-]+", account):
            raise ConfigError(f"[platforms.{name}] needs an `account` label: letters, digits, - _ .")
        platforms[name] = PlatformSettings(account=account, client_id=str(table.get("client_id", "")))

    masters = data.get("masters_dir")
    return Settings(
        home=home,
        timezone=timezone,
        export_dir=Path(str(data.get("export_dir", home / "exports"))).expanduser(),
        masters_dir=Path(str(masters)).expanduser() if masters else None,
        writer=writer,
        platforms=platforms,
    )
