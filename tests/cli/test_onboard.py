"""Setting up from a chat: the settings file is started and turned on for a network, and connecting refuses
clearly when something is missing. The browser sign-in itself is covered by the connect service's tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from videochain.auth.secrets import open_store
from videochain.config.settings import ConfigError, Settings, load
from videochain.frontend.onboard import (
    LABELS,
    connect_network,
    enable_platform,
    ensure_settings,
    env_name,
    network_setup,
    setup_text,
)
from videochain.frontend.wiring import app_secret_name, writer
from videochain.platforms.instagram import InstagramPlatform
from videochain.platforms.registry import KITS
from videochain.recipe.brief import RecipeError
from videochain.services.connect import Connected
from videochain.services.context import Refused


@pytest.fixture(autouse=True)
def _this_computers_timezone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("videochain.frontend.onboard.local_zone", lambda: "America/Halifax")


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
    with pytest.raises(Refused, match=r'^"YouTube: client ID" is empty: fill in "YouTube: client ID" in the extension'):
        connect_network(home, "youtube", {})
    with pytest.raises(Refused, match=r'"Instagram: Meta app ID" is empty.*setup/meta.md.*connect instagram again'):
        connect_network(home, "instagram", {})
    with pytest.raises(Refused, match=r'"TikTok: client key" is empty'):
        connect_network(home, "tiktok", {})
    with pytest.raises(Refused, match="set up from the command line"):
        connect_network(home, "pinterest", {})


def test_a_field_left_empty_in_the_desktop_app_counts_as_empty(tmp_path: Path) -> None:
    unset = {
        "VIDEOCHAIN_YOUTUBE_CLIENT_ID": "${user_config.youtube_client_id}",
        "VIDEOCHAIN_TIMEZONE": "${user_config.timezone}",
    }
    with pytest.raises(Refused, match=r'"YouTube: client ID" is empty'):
        connect_network(tmp_path / "home", "youtube", unset)
    assert str(load(tmp_path / "home").timezone) == "America/Halifax"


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
    """The form's timezone is free text. One nobody knows never reaches the file: this computer's is used, and `setup`
    says so in plain words."""
    home, env = tmp_path / "home", {"VIDEOCHAIN_TIMEZONE": typed}
    assert ensure_settings(home, env)
    assert str(load(home).timezone) == "America/Halifax"
    shown = setup_text(home, env)
    assert "is not one I know, so I am using America/Halifax" in shown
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
    with the form's value once it is a real one, with this computer's until then."""
    home = tmp_path / "home"
    ensure_settings(home, {})
    file = home / "config.toml"
    locked = file.read_text(encoding="utf-8").replace('timezone = "America/Halifax"', 'timezone = "Toronto"')
    file.write_text(locked, encoding="utf-8")
    with pytest.raises(ConfigError, match="unknown timezone"):
        load(home)
    assert "so I am using America/Halifax" in setup_text(home, {"VIDEOCHAIN_TIMEZONE": "Toronto"})
    assert str(load(home).timezone) == "America/Halifax"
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


def signs_in(monkeypatch: pytest.MonkeyPatch, *found: Connected) -> list[dict[str, object]]:
    """Stand in for the browser sign-in: it answers with `found`. Returns what each sign-in was asked with."""
    asked: list[dict[str, object]] = []

    def sign_in(settings: Settings, name: str, **how: object) -> list[Connected]:
        asked.append({"name": name, **how})
        return list(found)

    monkeypatch.setattr("videochain.frontend.onboard.sign_in", sign_in)
    return asked


YOUTUBE_FORM = {"VIDEOCHAIN_YOUTUBE_CLIENT_ID": "new.apps", "VIDEOCHAIN_YOUTUBE_CLIENT_SECRET": "made-up"}


def test_new_keys_in_the_form_replace_the_settings_files_client_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sign-in used the form's client ID while renewing tokens used the file's: after a sign-in that worked,
    the file says the same as the form."""
    home = tmp_path / "home"
    ensure_settings(home, {})
    enable_platform(load(home), "youtube", "old.apps", "my-channel")
    asked = signs_in(monkeypatch, Connected("youtube", "my-channel"))
    said = connect_network(home, "youtube", YOUTUBE_FORM)
    assert asked[0]["client_id"] == "new.apps" and asked[0]["account"] == "my-channel"
    youtube = load(home).platforms["youtube"]
    assert (youtube.client_id, youtube.account) == ("new.apps", "my-channel")
    assert "Its client ID in your settings was updated" in said
    assert "updated" not in connect_network(home, "youtube", YOUTUBE_FORM)  # the same again changes nothing


def test_a_sign_in_that_fails_leaves_the_settings_files_client_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    ensure_settings(home, {})
    enable_platform(load(home), "youtube", "old.apps", "my-channel")

    def refused(*_args: object, **_how: object) -> list[Connected]:
        raise Refused("the platform said no")

    monkeypatch.setattr("videochain.frontend.onboard.sign_in", refused)
    with pytest.raises(Refused, match="said no"):
        connect_network(home, "youtube", YOUTUBE_FORM)
    assert load(home).platforms["youtube"].client_id == "old.apps"


def test_a_client_id_the_file_cannot_take_safely_still_connects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A table written as one line cannot be edited line by line: it is left alone, and the sign-in stands."""
    home = tmp_path / "home"
    ensure_settings(home, {})
    file = home / "config.toml"
    text = file.read_text(encoding="utf-8").replace(
        "[platforms.local]",
        '[platforms]\nyoutube = { enabled = true, account = "mine", client_id = "old.apps" }\n\n[platforms.local]',
    )
    file.write_text(text, encoding="utf-8")
    signs_in(monkeypatch, Connected("youtube", "mine"))
    said = connect_network(home, "youtube", YOUTUBE_FORM)
    assert said.startswith("Connected youtube: mine.") and "updated" not in said
    assert file.read_text(encoding="utf-8") == text


def test_messages_name_the_fields_as_the_form_titles_them() -> None:
    """A message that says "client ID" is no help to someone looking at a field titled "TikTok: client key"."""
    manifest = json.loads((Path(__file__).parents[2] / "extension" / "manifest.json").read_text(encoding="utf-8"))
    form = manifest["user_config"]
    titles = {
        "youtube": (form["youtube_client_id"]["title"], form["youtube_client_secret"]["title"]),
        "instagram": (form["meta_app_id"]["title"], form["meta_app_secret"]["title"]),
        "tiktok": (form["tiktok_client_key"]["title"], form["tiktok_client_secret"]["title"]),
    }
    assert titles == LABELS


def line_for(network: str, text: str) -> str:
    return next(
        line for line in text.splitlines() if line.strip().startswith(("todo", "ok")) and f" {network}:" in line
    )


def test_setup_says_ready_only_when_the_id_and_a_secret_are_both_there(tmp_path: Path) -> None:
    """With a client ID and no secret, `connect` would stop on the missing secret: setup must not say ready."""
    home = tmp_path / "home"
    nothing = line_for("tiktok", setup_text(home, {}))
    assert 'fill in "TikTok: client key" and "TikTok: client secret" in the extension\'s settings' in nothing
    assert "docs/setup/tiktok.md" in nothing and nothing.endswith(", then connect")

    only_id = line_for("tiktok", setup_text(home, {"VIDEOCHAIN_TIKTOK_CLIENT_ID": "made-up-key"}))
    assert 'fill in "TikTok: client secret" in' in only_id and "client key" not in only_id
    assert "ready to connect" not in only_id

    only_secret = line_for("instagram", setup_text(home, {"VIDEOCHAIN_META_CLIENT_SECRET": "made-up"}))
    assert 'fill in "Instagram: Meta app ID" in' in only_secret and "app secret" not in only_secret

    both = {"VIDEOCHAIN_TIKTOK_CLIENT_ID": "made-up-key", "VIDEOCHAIN_TIKTOK_CLIENT_SECRET": "made-up"}
    assert "ready to connect" in line_for("tiktok", setup_text(home, both))
    assert "made-up" not in setup_text(home, both)  # neither value is ever repeated


def test_a_secret_already_in_the_keyring_counts(tmp_path: Path) -> None:
    """After the first sign-in the person may clear the secret from the form: the kept one still serves."""
    home = tmp_path / "home"
    ensure_settings(home, {})
    open_store(home).set(app_secret_name(KITS["youtube"]), "made-up")
    shown = setup_text(home, {"VIDEOCHAIN_YOUTUBE_CLIENT_ID": "made-up.apps"})
    assert "ready to connect" in line_for("youtube", shown)
    assert "ready to connect" not in line_for("tiktok", shown)


def test_connecting_without_a_secret_names_the_forms_field(tmp_path: Path) -> None:
    """The sign-in asks for the secret only when the keyring has none; then the refusal names the field."""
    home = tmp_path / "home"
    with pytest.raises(Refused, match=r'^"TikTok: client secret" is empty: fill in "TikTok: client secret" in'):
        connect_network(home, "tiktok", {"VIDEOCHAIN_TIKTOK_CLIENT_ID": "made-up-key"})
    with pytest.raises(Refused, match=r'"Instagram: Meta app secret" is empty'):
        connect_network(home, "instagram", {"VIDEOCHAIN_META_CLIENT_ID": "1234567890"})


def test_no_instagram_account_says_what_to_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Meta signs the person in and returns Pages only when Instagram is not linked to the Page they picked."""
    signs_in(monkeypatch, Connected("facebook", "1111", "My Page"))
    env = {"VIDEOCHAIN_META_CLIENT_ID": "1234567890", "VIDEOCHAIN_META_CLIENT_SECRET": "made-up"}
    with pytest.raises(Refused) as refusal:
        connect_network(tmp_path / "home", "instagram", env)
    assert str(refusal.value) == (
        "Signed in, but Meta returned no Instagram account. Check that your Instagram is a professional account "
        "and is linked to the Facebook Page you selected, then connect again."
    )
    assert "instagram" not in load(tmp_path / "home").platforms  # nothing is turned on


def test_a_missing_anthropic_key_names_no_terminal_command(tmp_path: Path) -> None:
    home = tmp_path / "home"
    ensure_settings(home, {})
    file = home / "config.toml"
    file.write_text(
        file.read_text(encoding="utf-8").replace('writer = "manual"', 'writer = "claude"'), encoding="utf-8"
    )
    with pytest.raises(RecipeError, match="no Anthropic key yet: connect claude first") as refusal:
        writer(load(home))
    assert "videochain" not in str(refusal.value)


def test_connecting_names_the_account_and_follows_the_one_the_person_ticked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    ensure_settings(home, {})
    form = {env_name("instagram", "CLIENT_ID"): "1234", env_name("instagram", "CLIENT_SECRET"): "made-up"}
    monkeypatch.setattr(InstagramPlatform, "account_name", lambda self: f"Account {self.account_id}")
    signs_in(monkeypatch, Connected("instagram", "111"), Connected("instagram", "222"))
    said = connect_network(home, "instagram", form)
    assert said.startswith("Connected instagram: Account 111.") and "covers 2 accounts" in said
    signs_in(monkeypatch, Connected("instagram", "222"))  # they ticked only the other one
    said = connect_network(home, "instagram", form)
    assert said == "Connected instagram: Account 222." and load(home).platforms["instagram"].account == "222"
    signs_in(monkeypatch, Connected("instagram", "111"), Connected("instagram", "222"))
    assert "Account 222." in connect_network(home, "instagram", form)  # the one in use stays


def test_keys_pasted_on_the_setup_page_win_and_the_secret_is_checked_by_the_sign_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    asked = signs_in(monkeypatch, Connected("youtube", "youtube"))
    connect_network(home, "youtube", {}, typed=(" typed.apps ", " typed-secret "))
    assert asked[0]["client_id"] == "typed.apps" and asked[0]["fresh"] is True
    new_secret = asked[0]["new_secret"]
    assert callable(new_secret) and new_secret() == "typed-secret"
    assert load(home).platforms["youtube"].client_id == "typed.apps"  # kept for renewing the tokens


def test_a_pasted_client_id_unlike_the_forms_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Renewing the tokens reads the form's client ID first: with the page's secret it would fail later."""
    asked = signs_in(monkeypatch, Connected("youtube", "youtube"))
    with pytest.raises(Refused, match="the extension's settings hold another YouTube: client ID"):
        connect_network(tmp_path / "home", "youtube", YOUTUBE_FORM, typed=("typed.apps", "typed-secret"))
    connect_network(tmp_path / "home", "youtube", YOUTUBE_FORM, typed=("new.apps", "typed-secret"))  # the same one
    assert len(asked) == 1


def test_a_pasted_client_id_that_is_not_one_is_refused_before_signing_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = signs_in(monkeypatch, Connected("youtube", "youtube"))
    with pytest.raises(Refused, match="that client ID does not look right"):
        connect_network(tmp_path / "home", "youtube", {}, typed=('x"\n[evil]', "secret"))
    assert not asked


def test_each_network_says_where_it_stands(tmp_path: Path) -> None:
    home = tmp_path / "home"
    found = {n.network: n for n in network_setup(home, YOUTUBE_FORM)}
    assert list(found) == ["youtube", "instagram", "tiktok"]
    assert found["youtube"].state == "ready" and not found["youtube"].empty
    assert found["tiktok"].state == "todo" and found["tiktok"].empty == ("TikTok: client key", "TikTok: client secret")
    assert "the setup page walks the person through it" in setup_text(home, {}, page=True)
