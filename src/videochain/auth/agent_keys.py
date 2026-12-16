"""Keys for agents that reach the MCP server over HTTP: one key per agent, so each can be revoked alone.

A key is shown once, when it is made, and only its SHA-256 hash is kept, in `agent-keys.json` in the
settings folder. Keys are 256-bit random strings, so a plain hash is enough to make a stolen file useless.

A key can be made to only read (`read_only`): such an agent sees what is planned and how each post ended, and
changes nothing. It is for an agent that only answers questions, or that passes on what strangers wrote.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

KEYS_FILE = "agent-keys.json"
PREFIX = "vck_"  # so a leaked key is recognisable, and secret scanners can find it
READ_ONLY = "read"  # the stored access of an agent that may only read; a key without it may do everything
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,39}$")


class AgentKeyError(ValueError):
    """A refusal about agent keys, in words for the person."""


@dataclass(frozen=True)
class AgentKey:
    name: str
    created: str
    cards: bool = False  # the person trusts this agent's app to show them the approval card
    read_only: bool = False  # the agent may only read: no adding, changing, approving or sending


def _reads_only(entry: dict[str, Any]) -> bool:
    return entry.get("access") == READ_ONLY


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


class AgentKeys:
    def __init__(self, home: Path) -> None:
        self.file = home / KEYS_FILE

    def _read(self) -> dict[str, dict[str, Any]]:
        if not self.file.exists():
            return {}
        data = json.loads(self.file.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}

    def _write(self, data: dict[str, dict[str, Any]]) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        temp = self.file.with_suffix(".tmp")
        temp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        with contextlib.suppress(OSError):  # owner-only where the OS supports it
            temp.chmod(0o600)
        temp.replace(self.file)

    def add(self, name: str, *, read_only: bool = False) -> str:
        """Make a key for one agent and return it. It is never shown again. A `read_only` agent changes
        nothing."""
        name = name.strip()
        if not _NAME.match(name):
            raise AgentKeyError("an agent's name is 1 to 40 letters, digits, spaces, dots, dashes or underscores")
        data = self._read()
        if name in data:
            raise AgentKeyError(f"there is already a key named {name!r}: revoke it first, or pick another name")
        key = PREFIX + secrets.token_urlsafe(32)
        data[name] = {"sha256": _hash(key), "created": datetime.now(UTC).isoformat(timespec="seconds")}
        if read_only:
            data[name]["access"] = READ_ONLY
        self._write(data)
        return key

    def revoke(self, name: str) -> None:
        data = self._read()
        if name not in data:
            raise AgentKeyError(f"no key named {name!r}")
        del data[name]
        self._write(data)

    def list(self) -> list[AgentKey]:
        return [
            AgentKey(name, str(entry.get("created", "")), entry.get("cards") is True, _reads_only(entry))
            for name, entry in sorted(self._read().items())
        ]

    def trust(self, name: str, cards: bool) -> None:
        """Let this agent's app show the person the approval card in its chat, or stop it. A new key for the
        agent starts without it."""
        data = self._read()
        if name not in data:
            raise AgentKeyError(f"no key named {name!r}")
        if cards and _reads_only(data[name]):
            raise AgentKeyError(f"{name} only reads, so it asks for no approvals: there is no card to trust it with")
        data[name]["cards"] = cards
        self._write(data)

    def trusts_cards(self, name: str) -> bool:
        return self._read().get(name, {}).get("cards") is True

    def reads_only(self, name: str) -> bool:
        """Whether this agent may only read. Read on every call, so it holds the moment the key is remade. An
        agent with no key at all reads only too: it has nothing to change things with."""
        entry = self._read().get(name)
        return entry is None or _reads_only(entry)

    def fingerprint(self, name: str) -> str | None:
        """The stored hash of the agent's current key: a sign-in made with an older key no longer matches it."""
        return self._read().get(name, {}).get("sha256")

    @staticmethod
    def hash_of(key: str) -> str:
        return _hash(key)

    def who(self, key: str) -> str | None:
        """The name of the agent this key belongs to, or None. Compared in constant time."""
        if not key.startswith(PREFIX):
            return None
        digest = _hash(key)
        found = None
        for name, entry in self._read().items():
            if secrets.compare_digest(entry.get("sha256", ""), digest):
                found = name
        return found
