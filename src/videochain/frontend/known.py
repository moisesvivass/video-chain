"""The refusals a person or an agent can act on, and output that never leaks or crashes."""

from __future__ import annotations

import io
import logging
import sys

from ..config.settings import ConfigError
from ..domain.errors import PlatformError
from ..domain.states import IllegalTransition
from ..media.files import MediaError
from ..recipe.brief import RecipeError
from ..services.context import HasProblems, NotReady, Refused
from ..store.db import NotFound
from ..store.lock import Busy
from ..store.targets import NotEditable
from .show import InputError

# Errors whose message is meant for the person: shown as they are, never as a traceback
KNOWN = (
    ConfigError,
    InputError,
    NotReady,
    Refused,
    HasProblems,
    NotEditable,
    IllegalTransition,
    MediaError,
    RecipeError,
    PlatformError,
    Busy,
    NotFound,
)


def safe_output() -> None:
    """httpx logs every request URL at INFO, so never let it below WARNING; a console without UTF-8
    (cp1252 on Windows) must not crash on a caption's emoji; and output read by another program (an agent
    running the command) is UTF-8, so its accents and emoji arrive whole instead of in the local code page."""
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            if stream.isatty():
                stream.reconfigure(errors="replace")
            else:
                stream.reconfigure(encoding="utf-8", errors="replace")
