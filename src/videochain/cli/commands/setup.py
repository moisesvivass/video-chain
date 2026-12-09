"""`init` and `doctor`: get started, and check that everything is in place."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from ...auth.secrets import keyring_works, open_store
from ...auth.tokens import StoredTokens
from ...config.settings import (
    ConfigError,
    Settings,
    default_export_dir,
    legacy_export_dir,
    load,
    write_template,
)
from ...frontend.wiring import CLAUDE_KEY, SystemClock
from ...media.ffmpeg import MediaError, tool
from ...store.db import Database
from ._common import home_of


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str


def register(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = sub.add_parser("init", help="write a settings file to start from")
    p.add_argument("--timezone", default="UTC", help="your timezone, like America/Toronto (default UTC)")
    p.set_defaults(func=init)
    p = sub.add_parser("doctor", help="check ffmpeg, settings, secrets and each platform")
    p.add_argument("--json", action="store_true", help="machine-readable output, for agents")
    p.set_defaults(func=doctor)


def init(args: argparse.Namespace) -> int:
    path = write_template(home_of(args), args.timezone)
    print(f"Wrote {path}\nOpen it, enable your platforms, then run `videochain doctor`.")
    return 0


def _check(name: str, probe: Callable[[], str]) -> Check:
    try:
        return Check(name, True, probe())
    except (MediaError, ConfigError, OSError) as err:
        return Check(name, False, str(err))


def checks(home: Path) -> list[Check]:
    out = [
        Check("python", sys.version_info >= (3, 12), sys.version.split()[0]),
        _check("ffmpeg", lambda: tool("ffmpeg")),
        _check("ffprobe", lambda: tool("ffprobe")),
        Check("secrets", True, "OS keyring" if keyring_works() else "file with owner-only access (no keyring found)"),
    ]
    try:
        settings = load(home)
    except ConfigError as err:
        return [*out, Check("settings", False, str(err))]
    out.append(Check("settings", True, str(settings.file)))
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
        own = default_export_dir(settings.home).as_posix()
        hint = f'every install shares it: set export_dir = "{own}" (exports already there stay where they are)'
        return Check(name, True, f"{found.detail}; {hint}")
    account = settings.platforms[name].account
    connected = StoredTokens(open_store(settings.home), SystemClock(), {}).load(name, account) is not None
    return Check(name, connected, f"account {account}" if connected else f"run `videochain connect {name}`")


def _schema(settings: Settings) -> str:
    db = Database(settings.db_path)
    try:
        return f"{settings.db_path} (schema {db.version})"
    finally:
        db.close()


def _writable(folder: Path) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    probe = folder / ".videochain-write-test"
    probe.write_text("ok", encoding="utf-8")
    probe.unlink()
    return f"exports to {folder}"


def doctor(args: argparse.Namespace) -> int:
    found = checks(home_of(args))
    if args.json:
        print(json.dumps([asdict(c) for c in found], indent=2))
    else:
        for c in found:
            print(f"{'ok ' if c.ok else 'NO '} {c.name:<10} {c.detail}")
    return 0 if all(c.ok for c in found) else 1
