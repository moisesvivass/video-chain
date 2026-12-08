"""Where secrets live: the OS keyring, or a 0600 file when the system has no keyring."""

from __future__ import annotations

import contextlib
import json
import os
import stat
from pathlib import Path
from typing import Protocol

import keyring
import keyring.errors

SERVICE = "video-chain"


class SecretStore(Protocol):
    backend: str

    def get(self, name: str) -> str | None: ...
    def set(self, name: str, value: str) -> None: ...
    def delete(self, name: str) -> None: ...
    def names(self) -> list[str]: ...


class _Index:
    """The names of stored secrets (never their values), because a keyring cannot list them."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def read(self) -> list[str]:
        return sorted(json.loads(self.path.read_text("utf-8"))) if self.path.exists() else []

    def write(self, names: list[str]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(sorted(set(names))), "utf-8")


class KeyringStore:
    """The OS keyring: Windows Credential Manager, macOS Keychain, or the Secret Service on Linux."""

    backend = "keyring"

    def __init__(self, index_path: Path) -> None:
        self._index = _Index(index_path)

    def get(self, name: str) -> str | None:
        return keyring.get_password(SERVICE, name)

    def set(self, name: str, value: str) -> None:
        keyring.set_password(SERVICE, name, value)
        self._index.write([*self._index.read(), name])

    def delete(self, name: str) -> None:
        with contextlib.suppress(keyring.errors.PasswordDeleteError):
            keyring.delete_password(SERVICE, name)
        self._index.write([n for n in self._index.read() if n != name])

    def names(self) -> list[str]:
        return self._index.read()


class FileStore:
    """A JSON file readable only by its owner. Used when no keyring exists; `doctor` warns about it."""

    backend = "file"

    def __init__(self, path: Path) -> None:
        self.path = path

    def _read(self) -> dict[str, str]:
        if not self.path.exists():
            return {}
        data: dict[str, str] = json.loads(self.path.read_text("utf-8"))
        return data

    def _write(self, data: dict[str, str]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IRUSR | stat.S_IWUSR)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        self.path.chmod(stat.S_IRUSR | stat.S_IWUSR)

    def get(self, name: str) -> str | None:
        return self._read().get(name)

    def set(self, name: str, value: str) -> None:
        self._write({**self._read(), name: value})

    def delete(self, name: str) -> None:
        data = self._read()
        data.pop(name, None)
        self._write(data)

    def names(self) -> list[str]:
        return sorted(self._read())


def keyring_works() -> bool:
    try:
        backend = keyring.get_keyring()
    except keyring.errors.KeyringError:
        return False
    return "fail" not in type(backend).__module__ and getattr(backend, "priority", 0) > 0


def open_store(config_dir: Path) -> SecretStore:
    if keyring_works():
        return KeyringStore(config_dir / "secret-names.json")
    return FileStore(config_dir / "secrets.json")


def secret_name(platform: str, account_id: str, key: str) -> str:
    """One naming scheme for every secret: `<platform>:<account>:<key>`."""
    return f"{platform}:{account_id}:{key}"
