from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from videochain.config.settings import ConfigError, load, parse, write_template


def test_the_template_loads_as_written(tmp_path: Path) -> None:
    write_template(tmp_path, "America/Toronto")
    settings = load(tmp_path)
    assert settings.timezone.key == "America/Toronto"
    assert list(settings.platforms) == ["local"] and settings.writer == "manual"
    assert settings.db_path == tmp_path / "chain.db"


def test_init_never_overwrites(tmp_path: Path) -> None:
    write_template(tmp_path, "UTC")
    with pytest.raises(ConfigError, match="already exists"):
        write_template(tmp_path, "UTC")


def test_missing_settings_say_what_to_run(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="videochain init"):
        load(tmp_path)


@pytest.mark.parametrize(
    ("toml", "match"),
    [
        ('timezone = "Mars/Olympus"', "unknown timezone"),
        ('writer = "gpt"', "writer must be"),
        ("[platforms.myspace]\nenabled = true", "unknown platform"),
        ("[platforms.youtube]\nenabled = true", "needs an `account`"),
        ('[platforms.youtube]\nenabled = true\naccount = "a b; rm"', "needs an `account`"),
    ],
)
def test_bad_settings_are_explained(tmp_path: Path, toml: str, match: str) -> None:
    with pytest.raises(ConfigError, match=match):
        parse(tmp_path, tomllib.loads(toml))


def test_disabled_platforms_are_left_out(tmp_path: Path) -> None:
    data = tomllib.loads('[platforms.youtube]\nenabled = false\naccount = "c"')
    assert parse(tmp_path, data).platforms == {}
