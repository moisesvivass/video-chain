"""The writer that needs no AI: the person's notes become the draft on every platform."""

from __future__ import annotations

from ..domain.models import Draft
from .brief import Brief


class ManualWriter:
    author = "person"
    frames = 0
    metered = False

    def write(self, brief: Brief) -> dict[str, Draft]:
        notes = brief.notes.strip()
        first_line = notes.partition("\n")[0]
        return {
            platform: Draft(version=0, text=notes, title=first_line[: limits.title_max or None])
            for platform, limits in brief.platforms.items()
        }
