"""Load and validate `config.toml`. Secrets never live here: they are in the OS keyring."""

from __future__ import annotations

import copy
import os
import re
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import platformdirs
import tzlocal

from ..domain.credentials import secret_kind
from ..domain.paths import shown_path

KNOWN_PLATFORMS = ("local", "youtube", "tiktok", "instagram", "facebook", "pinterest")
WRITERS = ("manual", "claude")
HOME_ENV = "VIDEOCHAIN_HOME"
CONFIG_NAME = "config.toml"
# Written by `init`: git then never tracks the settings folder, even inside a repository made later.
HOME_GITIGNORE = "# Nothing in this folder belongs in git.\n*\n"
# Setting names that only ever hold a secret. The settings file has none of these on purpose.
_SECRET_KEYS = re.compile(
    r"^\s*#?\s*(client_secret|secret|token|access_token|refresh_token|password|api_key)\s*=", re.I
)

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
#
# Options every video on this platform starts with. `videochain add --option` changes them for one video.
# [platforms.youtube.options]
# made_for_kids = false
"""


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class PlatformSettings:
    account: str
    client_id: str = ""
    options: dict[str, str] = field(default_factory=dict)  # defaults for every target on this platform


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


def form_home(value: str) -> Path:
    """The folder an app's settings form gives. Until the person saves the form, an app may pass it empty or as
    a `${...}` placeholder it did not fill in: both mean the form's default, `video-chain` in their home."""
    value = value.strip()
    if not value or value.startswith("${"):
        return Path.home() / "video-chain"
    return Path(value).expanduser()


def default_home() -> Path:
    """`VIDEOCHAIN_HOME` if set, else the OS's per-user config folder."""
    if env := os.environ.get(HOME_ENV):
        return form_home(env)
    return platformdirs.user_config_path("video-chain", appauthor=False)


def default_export_dir(home: Path) -> Path:
    """Where the `local` platform writes, unless the settings say otherwise: inside this install's own folder,
    because target ids restart at 1 in each install and two installs must not write into one folder."""
    return home / "exports"


def legacy_export_dir() -> Path:
    """The folder every install shared before the default moved into each install's home. `doctor` points it
    out, since configs written then still name it."""
    return Path.home() / "video-chain-exports"


def zone(name: str) -> ZoneInfo | None:
    """The timezone with this name, or None when there is none: `Toronto`, `GMT-5`, an empty name, a path."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):  # OSError: characters no file name may have
        return None


def local_zone() -> str:
    """The name of this computer's own timezone, or UTC when the system does not say."""
    try:
        name = tzlocal.get_localzone_name()
    except (LookupError, ValueError, OSError):  # LookupError: a system timezone with no known name
        return "UTC"
    return name if name and zone(name) else "UTC"


def _unknown_timezone(name: object) -> ConfigError:
    return ConfigError(f"unknown timezone {name!r}: use a name like America/Toronto")


def write_template(home: Path, timezone: str) -> Path:
    """Start the settings file. A timezone nobody knows is refused before anything is written: a file holding
    one could not be loaded again."""
    path = home / CONFIG_NAME
    if path.exists():
        raise ConfigError(f"{shown_path(path)} already exists: edit it instead")
    if zone(timezone) is None:
        raise _unknown_timezone(timezone)
    home.mkdir(parents=True, exist_ok=True)
    (home / ".gitignore").write_text(HOME_GITIGNORE, encoding="utf-8")  # before anything else lands here
    export_dir = default_export_dir(home).as_posix()
    path.write_text(TEMPLATE.format(timezone=timezone, export_dir=export_dir), encoding="utf-8")
    return path


def check_home(home: Path) -> None:
    """The chain's home may not be a folder git would track: its database and settings would be one
    `git add .` away from a public repository. A folder whose own .gitignore ignores everything (what `init`
    writes) is safe even inside a repository, such as a dotfiles repository in the person's home."""
    where = home.resolve()
    repo = next((p for p in (where, *where.parents) if (p / ".git").exists()), None)
    if repo and not _ignores_everything(home):
        raise ConfigError(
            f"the settings folder {shown_path(home)} is inside the git repository {shown_path(repo)} and git would "
            "track it: move it "
            f"outside, or put a .gitignore containing * in it, so your database and settings can never be committed"
        )


def secret_lines(text: str) -> list[tuple[int, str]]:
    """(line number, what it holds) for every line of a settings file that holds or names a secret."""
    found = []
    for number, line in enumerate(text.splitlines(), start=1):
        kind = secret_kind(line) or ("a secret setting" if _SECRET_KEYS.match(line) else None)
        if kind:
            found.append((number, kind))
    return found


def _ignores_everything(home: Path) -> bool:
    """Whether the folder's own .gitignore is the one `init` writes: `*` and nothing that un-ignores a file."""
    ignore = home / ".gitignore"
    if not ignore.is_file():
        return False
    rules = [line.strip() for line in ignore.read_text(encoding="utf-8").splitlines()]
    return [rule for rule in rules if rule and not rule.startswith("#")] == ["*"]


def check_no_secrets(path: Path, text: str) -> None:
    """Refuse a settings file holding a secret. Names the line and the kind, never the value."""
    if found := secret_lines(text):
        where = ", ".join(f"line {n} ({kind})" for n, kind in found)
        raise ConfigError(
            f"{shown_path(path)} holds what looks like a secret: {where}. Delete it from the file. Secrets belong only "
            "in your keyring: `videochain connect <platform> --new-secret` asks for it there. If it was ever "
            "shared or committed, revoke it in the platform's developer console and make a new one."
        )


def load(home: Path) -> Settings:
    check_home(home)
    path = home / CONFIG_NAME
    if not path.exists():
        raise ConfigError(f"no settings at {shown_path(path)}: run `videochain init`")
    return from_text(home, path, path.read_text(encoding="utf-8"))


def from_text(home: Path, path: Path, text: str) -> Settings:
    """The settings a file's text would give, with every check `load` makes. Refuses before anything is
    written when a program is about to change the file."""
    check_no_secrets(path, text)
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{shown_path(path)} is not valid TOML: {exc}") from None
    return parse(home, data)


_HEADER = re.compile(r"^\s*\[")
_WRITABLE = re.compile(r"^[A-Za-z0-9._@:+/-]{1,200}$")  # goes between quotes in the file: no quotes, no newlines


def set_value(home: Path, table: tuple[str, ...], key: str, value: str) -> bool:
    """Change one text setting in the settings file, and nothing else: `key` at the top of the file when
    `table` is empty, else under `[table]`. True when the file was rewritten; False when it already says so,
    or when the place for it was not found (a table written another way), and then nothing is touched.

    The new text is read back before it is written: it must differ from the old only in this one value, and
    pass every check `load` makes. Otherwise ConfigError, and the file stays as it was."""
    path = home / CONFIG_NAME
    text = path.read_text(encoding="utf-8")
    try:
        before = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{shown_path(path)} is not valid TOML: {exc}") from None
    if not _WRITABLE.match(value):
        raise ConfigError(f"{value!r} cannot go in the settings file as is: change `{key}` there by hand")
    wanted = copy.deepcopy(before)
    inner: Any = wanted
    for name in table:
        inner = inner.get(name) if isinstance(inner, dict) else None
    if not isinstance(inner, dict) or inner.get(key) == value:
        return False
    inner[key] = value

    lines = text.splitlines()
    start = 0
    if table:
        header = re.compile(r"^\s*\[\s*" + r"\s*\.\s*".join(map(re.escape, table)) + r"\s*\]\s*(#.*)?$")
        found = next((i for i, line in enumerate(lines) if header.match(line)), None)
        if found is None:
            return False
        start = found + 1
    end = next((i for i in range(start, len(lines)) if _HEADER.match(lines[i])), len(lines))
    assignment, written = re.compile(rf"^\s*{re.escape(key)}\s*="), f'{key} = "{value}"'
    at = next((i for i in range(start, end) if assignment.match(lines[i])), None)
    if at is None:
        lines.insert(start, written)
    else:
        lines[at] = written
    changed = "\n".join(lines) + "\n"
    try:
        after = tomllib.loads(changed)
    except tomllib.TOMLDecodeError:
        after = None
    if after != wanted:
        raise ConfigError(f"could not change `{key}` in {shown_path(path)} safely: change it there by hand")
    from_text(home, path, changed)
    path.write_text(changed, encoding="utf-8")
    return True


def _options(name: str, table: object) -> dict[str, str]:
    """`[platforms.NAME.options]` as the strings adapters read: true and false in lower case, numbers as text."""
    if not isinstance(table, dict):
        raise ConfigError(f"[platforms.{name}.options] must be a table of names and values")
    out: dict[str, str] = {}
    for key, value in table.items():
        if isinstance(value, bool):
            out[key] = "true" if value else "false"
        elif isinstance(value, (str, int)):
            out[key] = str(value)
        else:
            raise ConfigError(f"[platforms.{name}.options] {key} must be text, a number, true or false")
    return out


TOP_KEYS = frozenset({"timezone", "export_dir", "masters_dir", "writer", "platforms"})
PLATFORM_KEYS = frozenset({"enabled", "account", "client_id", "options"})


def _refuse_unknown(where: str, keys: Iterable[str], known: frozenset[str]) -> None:
    unknown = sorted(set(keys) - known)
    if unknown:
        raise ConfigError(f"{where}: unknown setting {', '.join(unknown)} (known: {', '.join(sorted(known))})")


def parse(home: Path, data: dict[str, Any]) -> Settings:
    _refuse_unknown(CONFIG_NAME, data, TOP_KEYS)
    timezone = zone(str(data.get("timezone", "UTC")))
    if timezone is None:
        raise _unknown_timezone(data.get("timezone"))
    writer = str(data.get("writer", "manual"))
    if writer not in WRITERS:
        raise ConfigError(f"writer must be one of {', '.join(WRITERS)}, not {writer!r}")

    platforms: dict[str, PlatformSettings] = {}
    for name, table in dict(data.get("platforms", {})).items():
        if name not in KNOWN_PLATFORMS:
            raise ConfigError(f"unknown platform {name!r}: known are {', '.join(KNOWN_PLATFORMS)}")
        if isinstance(table, dict):
            _refuse_unknown(f"[platforms.{name}]", table, PLATFORM_KEYS)
        if not isinstance(table, dict) or not table.get("enabled", False):
            continue
        account = str(table.get("account", "")).strip()
        if not re.fullmatch(r"[\w.-]+", account):
            raise ConfigError(f"[platforms.{name}] needs an `account` label: letters, digits, - _ .")
        platforms[name] = PlatformSettings(
            account=account, client_id=str(table.get("client_id", "")), options=_options(name, table.get("options", {}))
        )

    masters = data.get("masters_dir")
    return Settings(
        home=home,
        timezone=timezone,
        export_dir=Path(str(data.get("export_dir", default_export_dir(home)))).expanduser(),
        masters_dir=Path(str(masters)).expanduser() if masters else None,
        writer=writer,
        platforms=platforms,
    )
