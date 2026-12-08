"""The writer that needs no AI: the person's notes become the draft on every platform."""

from __future__ import annotations

from ..domain.models import Draft
from .brief import Brief


class ManualWriter:
    author = "person"
    frames = 0

    def write(self, brief: Brief) -> dict[str, Draft]:
        first_line, _, _ = brief.notes.strip().partition("\n")
        drafts = {}
        for platform, limits in brief.platforms.items():
            title = first_line[: limits.title_max] if limits.title_max else first_line
            drafts[platform] = Draft(version=0, text=brief.notes.strip(), title=title)
        return drafts
