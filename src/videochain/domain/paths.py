"""How a path on this computer is written for a person or an agent: with the home folder as `~`.

The folders above a file often carry the person's own name (C:\\Users\\name, /home/name). Chats, logs and
screenshots get shared; `~` keeps that name out of them, and a shell still reads it as the same folder. A path
outside the home folder is written as it is. Files and settings keep the real path: this is only for showing."""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname


def shown_path(path: Path | str, home: Path | None = None) -> str:
    """`path` with the home folder written as `~`, also when either is reached through a link (stored videos are
    resolved paths). Without a home folder to find (a service with no user), the path as it is."""
    path = Path(path)
    if home is None:
        try:
            home = Path.home()
        except RuntimeError:
            return str(path)
    for inside, base in ((path, home), (_real(path), _real(home))):
        try:
            rest = inside.relative_to(base)
        except ValueError:
            continue
        return str(Path("~", rest)) if rest.parts else "~"
    return str(path)


def _real(path: Path) -> Path:
    try:
        return path.resolve()
    except (OSError, RuntimeError):
        return path


def shown_link(link: str, home: Path | None = None) -> str:
    """A post's address: a `file:` one (a post exported on this computer) as its path, any other as it is."""
    if not link.startswith("file:"):
        return link
    parts = urlparse(link)
    if parts.netloc in ("", "localhost"):
        return shown_path(url2pathname(parts.path), home)
    # A network share (file://server/share/...), which only Windows writes: never in the home folder, so it is shown
    # whole, by its server too.
    return (
        f"//{parts.netloc}{unquote(parts.path)}" if os.name != "nt" else url2pathname(f"//{parts.netloc}{parts.path}")
    )
