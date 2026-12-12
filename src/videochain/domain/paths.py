"""How a path on this computer is written for a person or an agent: with the home folder as `~`.

The folders above a file often carry the person's own name (C:\\Users\\name, /home/name). Chats, logs and
screenshots get shared; `~` keeps that name out of them, and a shell still reads it as the same folder. A path
outside the home folder is written as it is. Files and settings keep the real path: this is only for showing."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname


def shown_path(path: Path | str, home: Path | None = None) -> str:
    """`path` with the home folder written as `~`."""
    path, home = Path(path), home if home is not None else Path.home()
    try:
        rest = path.relative_to(home)
    except ValueError:
        return str(path)
    return str(Path("~", rest)) if rest.parts else "~"


def shown_link(link: str, home: Path | None = None) -> str:
    """A post's address: a `file:` one (a post exported on this computer) as its path, any other as it is."""
    if not link.startswith("file:"):
        return link
    return shown_path(url2pathname(urlparse(link).path), home)
