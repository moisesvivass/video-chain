"""What the adapter tests share: a token provider, request body parsers and a video file."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl

import httpx

PATTERN = b"0123456789"


class Tokens:
    """Hands out one token and records what was asked; with `expect`, checks each ask is for that
    (platform, account)."""

    def __init__(self, token: str = "SENTINEL-TOKEN", expect: tuple[str, str] | None = None) -> None:  # noqa: S107
        self.token, self.expect = token, expect
        self.asked: list[tuple[str, str]] = []

    def access_token(self, platform: str, account_id: str) -> str:
        self.asked.append((platform, account_id))
        if self.expect is not None:
            assert (platform, account_id) == self.expect
        return self.token


def form(request: httpx.Request) -> dict[str, str]:
    """A form-encoded request body."""
    return dict(parse_qsl(request.content.decode()))


def body(request: httpx.Request) -> dict[str, Any]:
    """A JSON request body."""
    data: dict[str, Any] = json.loads(request.content)
    return data


def video_file(tmp_path: Path, size: int, name: str = "clip.mp4") -> Path:
    """A file of `size` bytes repeating "0123456789", so every offset holds a known byte."""
    path = tmp_path / name
    path.write_bytes((PATTERN * (size // len(PATTERN) + 1))[:size])
    return path
