"""What every command shares: loading the settings and opening the chain."""

from __future__ import annotations

import argparse
from pathlib import Path

from ...config.settings import Settings, default_home, load
from ...frontend.wiring import open_chain
from ...services.context import Context


def home_of(args: argparse.Namespace) -> Path:
    return Path(args.home) if args.home else default_home()


def settings_of(args: argparse.Namespace) -> Settings:
    return load(home_of(args))


def chain_of(args: argparse.Namespace) -> tuple[Settings, Context]:
    settings = settings_of(args)
    return settings, open_chain(settings)
