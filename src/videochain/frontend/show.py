"""How the CLI writes times, tables and the review screen."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from zoneinfo import ZoneInfo

from ..domain.models import Draft
from ..domain.rules import hidden


class InputError(ValueError):
    pass


def shown(value: str, allow: str = "") -> str:
    """A value as the terminal may print it: hidden characters written out, so nothing can move the cursor
    or fake a line. The checks refuse them in drafts; this also covers what platforms send back."""
    if not hidden(value, allow):
        return value
    return "".join(c.encode("unicode_escape").decode() if hidden(c, allow) else c for c in value)


def draft_lines(draft: Draft, label_width: int, sends: Collection[str] = ("title", "text", "tags")) -> list[str]:
    """A draft as both screens show it, field by field, with only the fields in `sends`."""
    pad = label_width + 2
    lines = [
        f"  {name + ':':<{pad}}{shown(value)}"
        for name, value in (("title", draft.title), ("tags", ", ".join(draft.tags)))
        if name in sends and (value or name == "title")
    ]
    return [*lines, "  text:", *(f"    {shown(line, allow=chr(9))}" for line in draft.text.split("\n"))]


def parse_when(text: str, tz: ZoneInfo) -> datetime:
    """`2026-12-10 18:00` in the person's timezone, or an ISO time with its own offset."""
    try:
        value = datetime.fromisoformat(text.strip().replace(" ", "T", 1))
    except ValueError:
        raise InputError(f"cannot read the time {text!r}: use YYYY-MM-DD HH:MM") from None
    return value if value.tzinfo else value.replace(tzinfo=tz)


def parse_option(text: str) -> tuple[str, str]:
    """`key=value`, as typed after `--option`."""
    key, sep, value = text.partition("=")
    if not sep or not key.strip():
        raise InputError(f"cannot read the option {text!r}: write it as name=value, for example made_for_kids=true")
    return key.strip(), value.strip()


def options_line(options: Mapping[str, str]) -> str:
    return shown(", ".join(f"{k}={v}" for k, v in sorted(options.items()))) or "none"


def when(value: datetime | None, tz: ZoneInfo) -> str:
    return value.astimezone(tz).strftime("%Y-%m-%d %H:%M %Z") if value else "now"


def table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    cells = [list(map(str, headers)), *([shown(str(c)) for c in row] for row in rows)]
    widths = [max(len(row[i]) for row in cells) for i in range(len(headers))]
    lines = ["  ".join(c.ljust(w) for c, w in zip(row, widths, strict=True)).rstrip() for row in cells]
    lines.insert(1, "  ".join("-" * w for w in widths))
    return "\n".join(lines)
