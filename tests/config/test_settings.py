from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from videochain.config.settings import (
    CONFIG_NAME,
    ConfigError,
    load,
    local_zone,
    parse,
    secret_lines,
    set_value,
    write_template,
    zone,
)


def test_the_template_loads_as_written(tmp_path: Path) -> None:
    write_template(tmp_path, "America/Toronto")
    settings = load(tmp_path)
    assert settings.timezone.key == "America/Toronto"
    assert list(settings.platforms) == ["local"] and settings.writer == "manual"
    assert settings.db_path == tmp_path / "chain.db"
    assert settings.export_dir == tmp_path / "exports"  # its own: two installs never share target folders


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
        ('timezon = "America/Toronto"', "unknown setting timezon"),  # a typo must not silently mean UTC
        ('[platforms.youtube]\nenable = true\naccount = "a"', "unknown setting enable"),
        ('[platforms.youtube]\nenabled = true\naccount = "a b; rm"', "needs an `account`"),
    ],
)
def test_bad_settings_are_explained(tmp_path: Path, toml: str, match: str) -> None:
    with pytest.raises(ConfigError, match=match):
        parse(tmp_path, tomllib.loads(toml))


def test_platform_options_become_the_text_adapters_read(tmp_path: Path) -> None:
    toml = """
[platforms.youtube]
enabled = true
account = "c"
[platforms.youtube.options]
made_for_kids = false
category_id = 22
board = "main"
"""
    options = parse(tmp_path, tomllib.loads(toml)).platforms["youtube"].options
    assert options == {"made_for_kids": "false", "category_id": "22", "board": "main"}


def test_an_option_that_is_not_a_plain_value_is_refused(tmp_path: Path) -> None:
    toml = """
[platforms.youtube]
enabled = true
account = "c"
[platforms.youtube.options]
boards = ["a"]
"""
    with pytest.raises(ConfigError, match="boards must be text, a number, true or false"):
        parse(tmp_path, tomllib.loads(toml))


def test_disabled_platforms_are_left_out(tmp_path: Path) -> None:
    data = tomllib.loads('[platforms.youtube]\nenabled = false\naccount = "c"')
    assert parse(tmp_path, data).platforms == {}


# --- Guardrails: the settings file and folder must never hold or leak a secret.

FAKE_SECRET = "GOCSPX-" + "x" * 28  # the shape of a Google client secret, not a real one


@pytest.mark.parametrize(
    "line",
    [
        f'client_secret = "{FAKE_SECRET}"',
        f'client_id = "{FAKE_SECRET}"',  # pasted into the wrong field
        'token = "anything"',
        "# api_key = " + "sk-ant-" + "y" * 30,  # even in a comment
    ],
)
def test_a_secret_in_the_settings_file_is_refused_without_showing_it(tmp_path: Path, line: str) -> None:
    write_template(tmp_path, "UTC")
    path = tmp_path / CONFIG_NAME
    path.write_text(path.read_text(encoding="utf-8") + line + "\n", encoding="utf-8")
    with pytest.raises(ConfigError) as caught:
        load(tmp_path)
    message = str(caught.value)
    assert "looks like a secret" in message and "keyring" in message
    assert FAKE_SECRET not in message and "sk-ant-y" not in message


def test_a_client_id_is_not_mistaken_for_a_secret(tmp_path: Path) -> None:
    write_template(tmp_path, "UTC")
    path = tmp_path / CONFIG_NAME
    extra = '[platforms.youtube]\nenabled = true\naccount = "me"\nclient_id = "1234-abc.apps.googleusercontent.com"\n'
    path.write_text(path.read_text(encoding="utf-8") + extra, encoding="utf-8")
    assert load(tmp_path).platforms["youtube"].client_id.endswith("googleusercontent.com")


def test_a_settings_folder_git_would_track_is_refused(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    write_template(tmp_path / "data", "UTC")
    (tmp_path / "data" / ".gitignore").unlink()
    with pytest.raises(ConfigError, match="git would track it"):
        load(tmp_path / "data")


def test_a_settings_folder_that_ignores_itself_may_sit_in_a_repository(tmp_path: Path) -> None:
    """A dotfiles repository in the person's home must not lock them out."""
    (tmp_path / ".git").mkdir()
    write_template(tmp_path / "data", "UTC")
    assert load(tmp_path / "data").home == tmp_path / "data"


def test_init_tells_git_to_ignore_the_settings_folder(tmp_path: Path) -> None:
    write_template(tmp_path, "UTC")
    assert (tmp_path / ".gitignore").read_text(encoding="utf-8").splitlines()[-1] == "*"


def test_secret_lines_name_the_line_and_never_the_value() -> None:
    assert secret_lines('timezone = "UTC"\nclient_secret = "whatever"\n') == [(2, "a secret setting")]


@pytest.mark.parametrize(
    "line",
    [
        'client_id = "1234-abc.apps.googleusercontent.com"',
        'account = "my-channel"',
        "# Secrets are never written here: `videochain connect` keeps them in your keyring.",
        'export_dir = "C:/Users/someone/video-chain-exports"',
    ],
)
def test_ordinary_settings_are_not_taken_for_secrets(line: str) -> None:
    assert secret_lines(line) == []


def test_a_gitignore_that_un_ignores_a_file_does_not_count(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    write_template(tmp_path / "data", "UTC")
    (tmp_path / "data" / ".gitignore").write_text("*\n!config.toml\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="git would track it"):
        load(tmp_path / "data")


@pytest.mark.parametrize("typed", ["Toronto", "GMT-5", "", "America", "../etc/passwd", 'UTC"\nwriter = "claude'])
def test_a_timezone_nobody_knows_is_refused_before_anything_is_written(tmp_path: Path, typed: str) -> None:
    """A file holding it could never be loaded again."""
    home = tmp_path / "home"
    with pytest.raises(ConfigError, match="unknown timezone"):
        write_template(home, typed)
    assert not home.exists()


def test_an_unknown_setting_names_the_real_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match=r"^config\.toml: unknown setting"):
        parse(tmp_path, {"timezon": "UTC"})


def test_one_value_is_changed_and_nothing_else(tmp_path: Path) -> None:
    write_template(tmp_path, "UTC")
    file = tmp_path / CONFIG_NAME
    file.write_text(
        file.read_text(encoding="utf-8")
        + '\n[platforms.youtube]\nenabled = true\naccount = "me"\nclient_id = "old.apps"  # mine\n'
        + '\n[platforms.tiktok]\nenabled = true\naccount = "me"\nclient_id = "tiktok-old"\n',
        encoding="utf-8",
    )
    before = tomllib.loads(file.read_text(encoding="utf-8"))
    assert set_value(tmp_path, (), "timezone", "America/Toronto")
    assert set_value(tmp_path, ("platforms", "youtube"), "client_id", "new.apps")
    after = tomllib.loads(file.read_text(encoding="utf-8"))
    before["timezone"], before["platforms"]["youtube"]["client_id"] = "America/Toronto", "new.apps"
    assert after == before  # tiktok's client_id, with the same name in another table, is untouched
    assert "# Your timezone" in file.read_text(encoding="utf-8")  # the comments stay
    assert not set_value(tmp_path, (), "timezone", "America/Toronto")  # already says so


def test_a_value_missing_from_its_table_is_added_there(tmp_path: Path) -> None:
    file = tmp_path / CONFIG_NAME
    file.write_text('writer = "manual"\n\n[platforms.youtube]\nenabled = true\naccount = "me"\n', encoding="utf-8")
    assert set_value(tmp_path, (), "timezone", "Europe/Madrid")
    assert set_value(tmp_path, ("platforms", "youtube"), "client_id", "new.apps")
    settings = load(tmp_path)
    assert settings.timezone.key == "Europe/Madrid" and settings.platforms["youtube"].client_id == "new.apps"
    assert not set_value(tmp_path, ("platforms", "tiktok"), "client_id", "x")  # no such table: nothing to change


@pytest.mark.parametrize(
    ("key", "value", "match"),
    [
        ("timezone", 'UTC"\n[platforms.evil]\nenabled = true\naccount = "x', "cannot go in the settings file"),
        ("timezone", "Mars/Olympus", "unknown timezone"),  # every check `load` makes is made before writing
        ("writer", "gpt", "writer must be"),
    ],
)
def test_a_change_the_file_could_not_be_loaded_with_is_never_written(
    tmp_path: Path, key: str, value: str, match: str
) -> None:
    write_template(tmp_path, "UTC")
    before = (tmp_path / CONFIG_NAME).read_text(encoding="utf-8")
    with pytest.raises(ConfigError, match=match):
        set_value(tmp_path, (), key, value)
    assert (tmp_path / CONFIG_NAME).read_text(encoding="utf-8") == before


def test_a_file_written_another_way_is_refused_not_guessed_at(tmp_path: Path) -> None:
    """A value hidden where a line edit cannot reach it safely (here a multi-line text that looks like the
    setting) makes the read-back differ, so nothing is written."""
    file = tmp_path / CONFIG_NAME
    text = 'export_dir = """\ntimezone = "UTC"\n"""\ntimezone = "UTC"\n'
    file.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="safely"):
        set_value(tmp_path, (), "timezone", "America/Toronto")
    assert file.read_text(encoding="utf-8") == text


def test_this_computers_timezone_is_a_name_the_settings_take(monkeypatch: pytest.MonkeyPatch) -> None:
    assert zone(local_zone()) is not None

    def unknown() -> str:
        raise LookupError

    monkeypatch.setattr("videochain.config.settings.tzlocal.get_localzone_name", unknown)
    assert local_zone() == "UTC"
