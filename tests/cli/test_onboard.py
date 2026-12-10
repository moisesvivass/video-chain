"""Setting up from a chat: the settings file is started and turned on for a network, and connecting refuses
clearly when something is missing. The browser sign-in itself is covered by the connect service's tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from videochain.config.settings import ConfigError, load
from videochain.frontend.onboard import connect_network, enable_platform, ensure_settings, env_name, setup_text
from videochain.services.context import Refused


def test_the_settings_folder_is_started_once_with_the_timezone(tmp_path: Path) -> None:
    home = tmp_path / "home"
    assert ensure_settings(home, {"VIDEOCHAIN_TIMEZONE": "America/Toronto"})
    assert str(load(home).timezone) == "America/Toronto"
    assert not ensure_settings(home, {})  # never written twice


def test_a_connected_network_is_turned_on_in_the_settings(tmp_path: Path) -> None:
    home = tmp_path / "home"
    ensure_settings(home, {})
    assert enable_platform(load(home), "youtube", "123-abc.apps.googleusercontent.com", "youtube")
    youtube = load(home).platforms["youtube"]
    assert youtube.client_id == "123-abc.apps.googleusercontent.com" and youtube.account == "youtube"
    assert not enable_platform(load(home), "youtube", "other", "other")  # a table already there is left alone


def test_nothing_odd_is_written_into_the_settings(tmp_path: Path) -> None:
    home = tmp_path / "home"
    ensure_settings(home, {})
    before = (home / "config.toml").read_text(encoding="utf-8")
    with pytest.raises(ConfigError):
        enable_platform(load(home), "youtube", 'x"\n[evil]', "youtube")
    with pytest.raises(ConfigError):  # an account label `load` would refuse is never written
        enable_platform(load(home), "youtube", "123-abc", "me@home")
    assert (home / "config.toml").read_text(encoding="utf-8") == before


def test_each_network_reads_its_own_apps_values() -> None:
    assert env_name("youtube", "CLIENT_ID") == "VIDEOCHAIN_YOUTUBE_CLIENT_ID"
    assert env_name("instagram", "CLIENT_SECRET") == "VIDEOCHAIN_META_CLIENT_SECRET"
    assert env_name("tiktok", "CLIENT_ID") == "VIDEOCHAIN_TIKTOK_CLIENT_ID"


def test_connecting_says_what_is_missing(tmp_path: Path) -> None:
    home = tmp_path / "home"
    with pytest.raises(Refused, match="no client ID for the youtube app yet"):
        connect_network(home, "youtube", {})
    with pytest.raises(Refused, match="set up from the command line"):
        connect_network(home, "pinterest", {})


def test_a_field_left_empty_in_the_desktop_app_counts_as_empty(tmp_path: Path) -> None:
    unset = {
        "VIDEOCHAIN_YOUTUBE_CLIENT_ID": "${user_config.youtube_client_id}",
        "VIDEOCHAIN_TIMEZONE": "${user_config.timezone}",
    }
    with pytest.raises(Refused, match="no client ID"):
        connect_network(tmp_path / "home", "youtube", unset)
    assert str(load(tmp_path / "home").timezone) == "UTC"


def test_a_table_turned_off_by_hand_is_not_written_twice(tmp_path: Path) -> None:
    home = tmp_path / "home"
    ensure_settings(home, {})
    file = home / "config.toml"
    file.write_text(file.read_text(encoding="utf-8") + '\n[platforms.youtube]\nenabled = false\naccount = "me"\n')
    before = file.read_text(encoding="utf-8")
    with pytest.raises(ConfigError, match="turned off"):
        enable_platform(load(home), "youtube", "123-abc", "youtube")
    assert file.read_text(encoding="utf-8") == before


@pytest.mark.parametrize("typed", ["Toronto", "EST5", "GMT-5", 'UTC"\n[platforms.evil]'])
def test_a_mistyped_timezone_in_the_form_does_not_lock_the_install(tmp_path: Path, typed: str) -> None:
    """The form's timezone is free text. One nobody knows never reaches the file: UTC is used, and `setup`
    says so in plain words."""
    home, env = tmp_path / "home", {"VIDEOCHAIN_TIMEZONE": typed}
    assert ensure_settings(home, env)
    assert str(load(home).timezone) == "UTC"
    shown = setup_text(home, env)
    assert "is not one I know, so I am using UTC" in shown
    assert "Use a name like America/Toronto in the extension's settings." in shown
    assert "\n[platforms.evil]" not in shown  # what was typed cannot fake a line of the answer


def test_setup_says_nothing_about_a_timezone_it_knows(tmp_path: Path) -> None:
    assert "not one I know" not in setup_text(tmp_path / "home", {"VIDEOCHAIN_TIMEZONE": "America/Toronto"})
    assert "not one I know" not in setup_text(tmp_path / "empty", {})


def test_a_timezone_changed_in_the_form_later_is_used(tmp_path: Path) -> None:
    home = tmp_path / "home"
    ensure_settings(home, {"VIDEOCHAIN_TIMEZONE": "America/Toronto"})
    assert not ensure_settings(home, {"VIDEOCHAIN_TIMEZONE": "Europe/Madrid"})
    assert str(load(home).timezone) == "Europe/Madrid"
    ensure_settings(home, {"VIDEOCHAIN_TIMEZONE": "Madrid"})  # a mistake later keeps the last good one
    assert str(load(home).timezone) == "Europe/Madrid"
    assert 'the timezone "Madrid" is not one I know, so I am using Europe/Madrid.' in setup_text(
        home, {"VIDEOCHAIN_TIMEZONE": "Madrid"}
    )
    ensure_settings(home, {})  # an empty field changes nothing
    assert str(load(home).timezone) == "Europe/Madrid"


def test_an_install_locked_by_an_older_version_opens_again(tmp_path: Path) -> None:
    """Older versions wrote the form's timezone unchecked, and then nothing loaded. The file is repaired:
    with the form's value once it is a real one, with UTC until then."""
    home = tmp_path / "home"
    ensure_settings(home, {})
    file = home / "config.toml"
    locked = file.read_text(encoding="utf-8").replace('timezone = "UTC"', 'timezone = "Toronto"')
    file.write_text(locked, encoding="utf-8")
    with pytest.raises(ConfigError, match="unknown timezone"):
        load(home)
    assert "so I am using UTC" in setup_text(home, {"VIDEOCHAIN_TIMEZONE": "Toronto"})
    assert str(load(home).timezone) == "UTC"
    file.write_text(locked, encoding="utf-8")
    ensure_settings(home, {"VIDEOCHAIN_TIMEZONE": "America/Toronto"})
    assert str(load(home).timezone) == "America/Toronto"


def test_a_settings_file_that_cannot_be_changed_safely_is_left_as_it_is(tmp_path: Path) -> None:
    home = tmp_path / "home"
    ensure_settings(home, {})
    file = home / "config.toml"
    file.write_text(file.read_text(encoding="utf-8") + "\nthis is not TOML\n", encoding="utf-8")
    before = file.read_text(encoding="utf-8")
    assert not ensure_settings(home, {"VIDEOCHAIN_TIMEZONE": "Europe/Madrid"})
    assert file.read_text(encoding="utf-8") == before
    with pytest.raises(ConfigError, match="not valid TOML"):  # and the person is told what is wrong with it
        setup_text(home, {"VIDEOCHAIN_TIMEZONE": "Europe/Madrid"})
