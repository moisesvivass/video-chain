"""The whole chain from the command line, on the `local` platform: no accounts, no keys."""

from __future__ import annotations

import io
import json
import logging
import re
import sys
from pathlib import Path

import pytest

from tests.factories import YOUTUBE_SETTINGS
from tests.fakes import MemoryStore
from videochain.cli.app import main
from videochain.config.settings import load
from videochain.frontend.calls import add_video
from videochain.frontend.known import safe_output
from videochain.frontend.show import options_line
from videochain.frontend.wiring import chain_for
from videochain.media.files import MediaError


def run(home: Path, *argv: str) -> int:
    return main(["--home", str(home), *argv])


def as_person(monkeypatch: pytest.MonkeyPatch, typed: str | None = None) -> None:
    """A person at a terminal who types the code shown (or `typed`)."""
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)

    def type_code(prompt: str) -> str:
        return typed if typed is not None else prompt.split("Type ")[1].split(" ")[0]

    monkeypatch.setattr("builtins.input", type_code)


def test_the_whole_chain_with_the_local_platform(
    home: Path, clip: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(home, "add", str(clip), "--to", "local", "--notes", "Bread at home\nFlour and patience.") == 0
    assert run(home, "draft", "1") == 0
    as_person(monkeypatch)
    assert run(home, "approve", "1") == 0
    assert run(home, "publish", "1") == 0
    assert run(home, "tick") == 0
    capsys.readouterr()
    assert run(home, "status") == 0
    out = capsys.readouterr().out
    assert "verified" in out
    sidecar = json.loads((tmp_path / "exports" / "1" / "post.json").read_text(encoding="utf-8"))
    assert sidecar["title"] == "Bread at home"


def test_approval_needs_a_person_at_a_terminal(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run(home, "add", str(clip), "--to", "local")
    run(home, "draft", "1")
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    assert run(home, "approve", "1") == 1
    assert "interactive terminal" in capsys.readouterr().err
    assert run(home, "publish", "1") == 1  # nothing was approved


def test_a_wrong_code_approves_nothing(home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run(home, "add", str(clip), "--to", "local")
    run(home, "draft", "1")
    as_person(monkeypatch, typed="yes")
    assert run(home, "approve", "1") == 1
    assert run(home, "publish", "1") == 1


def test_an_edit_after_approval_needs_a_new_approval(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run(home, "add", str(clip), "--to", "local")
    run(home, "draft", "1")
    as_person(monkeypatch)
    run(home, "approve", "1")
    assert run(home, "edit", "1", "--title", "Another title") == 0
    capsys.readouterr()
    assert run(home, "publish", "1") == 1
    assert "not approved yet" in capsys.readouterr().err


def test_options_are_shown_on_show_and_on_the_review_screen(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run(home, "add", str(clip), "--to", "local")
    run(home, "draft", "1")
    capsys.readouterr()
    assert run(home, "show", "1") == 0
    assert "options none" in capsys.readouterr().out
    as_person(monkeypatch)
    assert run(home, "approve", "1") == 0
    screen = capsys.readouterr().out
    assert "options:" not in screen
    assert "\n  title:      " in screen and "['" not in screen  # one line per field, not a list


def test_options_are_listed_in_name_order() -> None:
    assert options_line({"size": "big", "color": "red"}) == "color=red, size=big"


def test_a_usual_option_the_platform_does_not_read_is_refused_by_name(
    home: Path, clip: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = home / "config.toml"
    config.write_text(config.read_text() + '\n[platforms.local.options]\nshade = "blue"\n', encoding="utf-8")
    assert run(home, "add", str(clip), "--to", "local") == 1
    said = capsys.readouterr().err
    assert "local: there is no option 'shade' here (known: none), in [platforms.local.options] of the settings" in said


def test_edit_takes_an_option_with_or_without_its_platform_and_says_when_nothing_changed(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run(home, "add", str(clip), "--to", "local")
    run(home, "draft", "1")
    as_person(monkeypatch)
    run(home, "approve", "1")
    capsys.readouterr()
    assert run(home, "edit", "1", "--remove-option", "local.shade") == 0  # was never set
    assert "Target 1 is still approved: nothing it publishes changed." in capsys.readouterr().out
    assert run(home, "edit", "1", "--option", "local.shade=blue") == 1
    assert "there is no option 'shade' here" in capsys.readouterr().err  # the prefix was understood


@pytest.mark.parametrize(
    ("option", "said"),
    [
        ("youtube.made_for_kids=true", "options for youtube, which this video is not going to (local)"),
        ("made_for_kids=true", "start the option with its platform, e.g. local.made_for_kids"),
        ("made_for_kids", "write it as name=value"),
    ],
)
def test_a_badly_written_option_is_explained(
    home: Path, clip: Path, capsys: pytest.CaptureFixture[str], option: str, said: str
) -> None:
    assert run(home, "add", str(clip), "--to", "local", "--option", option) == 1
    assert said in capsys.readouterr().err


def test_errors_are_one_plain_line(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(home, "show", "99") == 1
    assert capsys.readouterr().err.strip() == "error: no target 99"


def test_doctor_json_reports_each_check(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(home, "doctor", "--json")
    names = {c["name"] for c in json.loads(capsys.readouterr().out)}
    assert {"python", "settings", "database", "local"} <= names


class _Console(io.BytesIO):
    def isatty(self) -> bool:
        return True


def test_output_is_safe_on_a_console_without_utf8(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _Console()
    console = io.TextIOWrapper(raw, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", console)
    safe_output()
    print("caption 🎬")
    console.flush()
    assert raw.getvalue() == b"caption ?\r\n" or raw.getvalue() == b"caption ?\n"
    assert logging.getLogger("httpx").level == logging.WARNING


def test_output_read_by_another_program_is_utf8_whatever_the_code_page(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = io.BytesIO()
    piped = io.TextIOWrapper(raw, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", piped)
    safe_output()
    print("subió 🎬", end="")
    piped.flush()
    assert raw.getvalue() == "subió 🎬".encode()


def test_every_state_publish_can_stop_in_has_a_next_step() -> None:
    from videochain.domain.states import State
    from videochain.frontend.calls import NEXT
    from videochain.services.tick import STEPS

    # publishing only exists during a run, and publish never leaves a target approved
    waiting = {state for state, _ in STEPS} - {State.PUBLISHING, State.APPROVED}
    assert waiting | {State.MISMATCH} <= set(NEXT)


def test_the_secret_hint_names_a_real_connect_option(capsys: pytest.CaptureFixture[str]) -> None:
    from videochain.auth.oauth import _TOKEN_HINTS

    with pytest.raises(SystemExit):
        main(["connect", "--help"])
    assert "--new-secret" in _TOKEN_HINTS["invalid_client"] and "--new-secret" in capsys.readouterr().out


def test_a_mispasted_client_secret_is_refused_and_not_saved(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = home / "config.toml"
    config.write_text(config.read_text(encoding="utf-8") + YOUTUBE_SETTINGS, encoding="utf-8")
    store = MemoryStore()
    monkeypatch.setattr("videochain.frontend.wiring.open_store", lambda _home: store)
    monkeypatch.setattr("getpass.getpass", lambda _prompt: "1234-abc.apps.googleusercontent.com")
    assert run(home, "connect", "youtube") != 0
    assert "client ID" in capsys.readouterr().err
    assert store.values == {}


def test_approving_twice_says_so_without_asking_for_a_code(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run(home, "add", str(clip), "--to", "local")
    run(home, "draft", "1")
    as_person(monkeypatch)
    run(home, "approve", "1")
    monkeypatch.setattr("builtins.input", lambda prompt: pytest.fail("asked for a code"))
    capsys.readouterr()
    assert run(home, "approve", "1") == 0
    assert "already approved" in capsys.readouterr().out


def test_a_target_that_cannot_be_approved_is_refused_before_the_code(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run(home, "add", str(clip), "--to", "local")
    run(home, "draft", "1")
    as_person(monkeypatch)
    run(home, "approve", "1")
    run(home, "publish", "1")
    monkeypatch.setattr("builtins.input", lambda prompt: pytest.fail("asked for a code"))
    assert run(home, "approve", "1") == 1
    assert "cannot approve a target that is verified" in capsys.readouterr().err


def test_draft_says_who_wrote_it(home: Path, clip: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(home, "add", str(clip), "--to", "local", "--notes", "Bread")
    assert run(home, "draft", "1") == 0
    assert "taken from the notes" in capsys.readouterr().out


def test_show_skips_empty_tags(home: Path, clip: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(home, "add", str(clip), "--to", "local", "--notes", "Bread")
    run(home, "draft", "1")
    capsys.readouterr()
    assert run(home, "show", "1") == 0
    assert "tags:" not in capsys.readouterr().out


def test_doctor_points_out_the_old_shared_export_folder(
    home: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    config = home / "config.toml"
    shared = (tmp_path / "video-chain-exports").as_posix()
    config.write_text(re.sub(r'export_dir = ".*"', f'export_dir = "{shared}"', config.read_text()), encoding="utf-8")
    run(home, "doctor")
    assert "every install shares it" in capsys.readouterr().out


def test_tables_write_out_what_a_platform_sends_back_instead_of_obeying_it() -> None:
    """An error or link from a network is remote data: an escape code in it must not move the cursor."""
    from videochain.frontend.show import table

    shown = table(("note",), [("bad\x1b[2Aline",)])
    assert "\x1b" not in shown and "bad\\x1b[2Aline" in shown


def test_init_refuses_a_timezone_nobody_knows(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """`init --timezone Toronto` must not write a file that nothing can load afterwards."""
    home = tmp_path / "fresh"
    assert run(home, "init", "--timezone", "Toronto") != 0
    assert "unknown timezone 'Toronto': use a name like America/Toronto" in capsys.readouterr().err
    assert not (home / "config.toml").exists()
    assert run(home, "init", "--timezone", "America/Toronto") == 0


@pytest.mark.parametrize("wrap", ['"{}"', "'{}'", '  "{}"  ', '" {} "', "{}  "])
def test_a_pasted_path_may_come_wrapped_in_quotes(home: Path, clip: Path, wrap: str) -> None:
    """Windows "Copy as path" puts the path in quotes, and people paste it into the chat as it is."""
    with chain_for(load(home)) as ctx:
        said = add_video(load(home), ctx, Path(wrap.format(clip)), ["local"])
    assert said.startswith("Post 1: clip.mp4")


def test_a_path_that_is_wrong_is_still_refused(home: Path, tmp_path: Path) -> None:
    with chain_for(load(home)) as ctx, pytest.raises(MediaError, match="no such file"):
        add_video(load(home), ctx, Path(f'"{tmp_path / "missing.mp4"}"'), ["local"])


def test_agenda_names_the_next_step_as_a_command(
    home: Path, clip: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "Videos"
    monkeypatch.setenv("VIDEOCHAIN_VIDEOS", str(folder))
    folder.mkdir()
    (folder / "soup.mp4").write_bytes(clip.read_bytes())
    assert run(home, "agenda") == 0
    out = capsys.readouterr().out
    assert "- soup.mp4" in out and "`videochain add`" in out
    assert run(home, "agenda", "--since", "not a time") != 0
