"""What a writer is given, and what it gives back."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from ..domain.models import Draft, Limits, MediaInfo


@dataclass(frozen=True)
class Brief:
    """One video and the platforms it is going to."""

    notes: str  # what the person says the video is about, in their words
    media: MediaInfo
    frames: tuple[Path, ...]
    platforms: dict[str, Limits]


class RecipeError(RuntimeError):
    """The writer could not produce drafts. The message is safe to show: it never holds a key."""


class Writer(Protocol):
    author: str
    frames: int  # how many still frames it wants to look at
    metered: bool  # calls a paid API: counted against the daily cap

    def write(self, brief: Brief) -> dict[str, Draft]:
        """One draft per platform in the brief. `version` is set by the store; writers return 0."""
        ...
