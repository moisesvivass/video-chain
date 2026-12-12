"""The doctor's checks: is everything in place to publish? Shared by `videochain doctor` and the MCP `setup`
tool, so both say the same thing."""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..auth.secrets import keyring_works, open_store
from ..auth.tokens import StoredTokens
from ..config.settings import ConfigError, Settings, default_export_dir, legacy_export_dir, load
from ..domain.paths import shown_path
from ..media.files import MediaError
from ..store.db import Database
from .wiring import CLAUDE_KEY, SystemClock


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str


def _check(name: str, probe: Callable[[], str]) -> Check:
    try:
        return Check(name, True, probe())
    except (MediaError, ConfigError) as err:
        return Check(name, False, str(err))
    except OSError as err:  # its own text names the whole path
        where = f": {shown_path(err.filename)}" if err.filename else ""
        return Check(name, False, f"{err.strerror or type(err).__name__}{where}")


def checks(home: Path) -> list[Check]:
    out = [
        Check("python", sys.version_info >= (3, 12), sys.version.split()[0]),
        Check("secrets", True, "OS keyring" if keyring_works() else "file with owner-only access (no keyring found)"),
    ]
    try:
        settings = load(home)
    except ConfigError as err:
        return [*out, Check("settings", False, str(err))]
    out.append(Check("settings", True, shown_path(settings.file)))
    out.append(_check("database", lambda: _schema(settings)))
    out += [_platform_check(settings, name) for name in settings.platforms]
    if settings.writer == "claude":
        has_key = open_store(settings.home).get(CLAUDE_KEY) is not None
        out.append(Check("writer", has_key, "Claude key stored" if has_key else "run `videochain connect claude`"))
    return out


def _platform_check(settings: Settings, name: str) -> Check:
    if name == "local":
        found = _check(name, lambda: _writable(settings.export_dir))
        if not (found.ok and settings.export_dir == legacy_export_dir()):
            return found
        own = Path(shown_path(default_export_dir(settings.home))).as_posix()
        hint = f'every install shares it: set export_dir = "{own}" (exports already there stay where they are)'
        return Check(name, True, f"{found.detail}; {hint}")
    account = settings.platforms[name].account
    connected = StoredTokens(open_store(settings.home), SystemClock(), {}).load(name, account) is not None
    return Check(name, connected, f"account {account}" if connected else f"run `videochain connect {name}`")


def _schema(settings: Settings) -> str:
    db = Database(settings.db_path)
    try:
        return f"{shown_path(settings.db_path)} (schema {db.version})"
    finally:
        db.close()


def _writable(folder: Path) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    probe = folder / ".videochain-write-test"
    probe.write_text("ok", encoding="utf-8")
    probe.unlink()
    return f"exports to {shown_path(folder)}"
