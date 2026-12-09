"""The refusals a person or an agent can act on, and output that never leaks or crashes."""

from __future__ import annotations

import io
import logging
import sys

from ..config.settings import ConfigError
from ..domain.errors import PlatformError
from ..domain.states import IllegalTransition
from ..media.ffmpeg import MediaError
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
    """httpx logs every request URL at INFO, so never let it below WARNING; and a console without
    UTF-8 (cp1252 on Windows) must not crash on a caption's emoji."""
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")
