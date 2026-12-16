"""The phone on the approval page: each network's look, with the account, the text and the main settings, a
switch that needs no script and sends nothing, and every value escaped."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from tests.cli.test_approval_page import clock, decided, pages, screen  # noqa: F401  (fixtures, used by name)
from tests.fake_platform import FakePlatform
from tests.fakes import FixedClock
from tests.services.conftest import make_context, new_target
from videochain.domain.errors import ErrorKind, PlatformError
from videochain.frontend.approval_page import ApprovalPages, Post, Question
from videochain.frontend.page_look import LOOKS, document
from videochain.frontend.phone import phone_stage
from videochain.frontend.screen import IN_APP_WHO, _account, review_screen
from videochain.store.db import Database

TIKTOK = replace(screen("t"), network="TikTok", title="", text="Proof <i>overnight</i> #bread", muted=True)
REELS = replace(screen("r"), network="Instagram", title="", account="breadathome", text="Crumb shot")
SHORTS = replace(screen("s"), who="Only you", public=False, when="Friday, December 18, 2026 at 6:00 PM EST")


def look(page: str, i: int) -> str:
    return page.split(f"ui ui-{i} ", 1)[1].split('<div class="ui ', 1)[0].split("</div></div><div class=nav", 1)[0]


def test_each_network_has_its_own_look_with_the_account_and_the_text() -> None:
    page = phone_stage([TIKTOK, REELS, SHORTS], "/approve/x/video")
    tiktok, reels, shorts = look(page, 0), look(page, 1), look(page, 2)
    assert tiktok.startswith("tiktok") and "For You" in tiktok and "Proof &lt;i&gt;overnight&lt;/i&gt; #bread" in tiktok
    assert "Sound removed" in tiktok and "Original sound" not in tiktok  # what is heard, said where the app says it
    assert reels.startswith("reels") and "breadathome" in reels and "Follow" in reels and "Original audio" in reels
    assert shorts.startswith("shorts") and "Subscribe" in shorts
    assert "Bread &lt;b&gt;at&lt;/b&gt; home" in shorts and "<b>at</b>" not in page  # Shorts shows the title
    for name in ("TikTok", "Reels", "Shorts"):
        assert f"</svg>{name}</label>" in page


def test_the_main_settings_show_under_the_phone_for_each_network() -> None:
    page = phone_stage([TIKTOK, SHORTS], None)
    first, second = (page.split(f"says-{i}", 1)[1].split("</ul>", 1)[0] for i in (0, 1))
    assert "Everyone can see it" in first and "class=open" in first and "Right away" in first
    assert "Sound removed" in first and "Sound removed" not in second
    assert "Only you can see it" in second and "Friday, December 18, 2026 at 6:00 PM EST" in second
    assert "class=open" not in second


def test_the_switch_is_radio_buttons_outside_the_form_and_the_style_picks_the_look() -> None:
    page = phone_stage([TIKTOK, REELS, SHORTS], "/approve/x/video")
    assert page.count('type="radio"') == 3 and page.count(" checked>") == 1 and "<form" not in page
    assert re.findall(r'id="(look-\d)"', page) == ["look-0", "look-1", "look-2"]
    style = document("n", "t", "")
    for i in range(LOOKS):
        assert f"#look-{i}:checked ~ .phone .ui-{i}" in style and f"[for=look-{i}]" in style
    assert "<script" not in style


def test_more_networks_than_the_style_knows_show_the_first_ones() -> None:
    page = phone_stage([replace(SHORTS, digest=str(i)) for i in range(LOOKS + 2)], None)
    assert page.count('type="radio"') == LOOKS and f"ui-{LOOKS}" not in page
    assert f"the list says all {LOOKS + 2}" in page


def test_a_tiktok_draft_is_shown_as_a_draft_and_says_who_chooses() -> None:
    draft = replace(TIKTOK, who=IN_APP_WHO, public=False, drafted=True)
    page = phone_stage([draft], None)
    assert "Draft in your TikTok app" in page and "For You" not in page
    assert f"{IN_APP_WHO}<" in page and "can see it" not in page and "Sent to the app right away" in page


def test_the_phone_names_the_account_without_a_note_on_why_it_could_not_be_checked() -> None:
    unchecked = replace(REELS, account="123 (its name could not be checked: timeout)", handle="123")
    reels = look(phone_stage([unchecked], None), 0)
    assert "<b class=who>123</b>" in reels and "123 · Original audio" in reels and "timeout" not in reels


def test_two_accounts_on_one_network_are_told_apart_in_the_switch() -> None:
    page = phone_stage([SHORTS, replace(SHORTS, handle="Second channel")], None)
    assert page.count("</svg>Shorts<span class=whose>") == 2 and "<span class=whose>Second channel</span>" in page
    assert "class=whose" not in phone_stage([SHORTS, TIKTOK], None)


def test_the_app_buttons_can_be_hidden_with_no_pointer_and_nothing_is_sent() -> None:
    page = phone_stage([TIKTOK], "/approve/x/video")
    assert '<input type="checkbox" class=pick id="bare">' in page and "<label class=bare for=bare>" in page
    assert "#bare:checked ~ .phone .ui" in document("n", "t", "")


def test_any_other_network_gets_a_plain_look() -> None:
    page = phone_stage([replace(REELS, network="Pinterest")], None)
    assert "ui ui-0 other" in page and ">Pinterest</label>" in page and "Follow" not in page


def test_without_the_file_the_phone_still_shows_the_words() -> None:
    page = phone_stage([TIKTOK], None)
    assert "<video" not in page and "not there any more" in page and "#bread" in page


def test_the_approval_page_shows_the_phone_and_its_switch_sends_nothing(
    pages: ApprovalPages,  # noqa: F811
    tmp_path: Path,
) -> None:
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"0123456789")
    url = pages.open([Post(3, SHORTS), Post(4, REELS)], video)
    page = httpx.get(url).text
    assert "class=phone" in page and 'class="shot' in page and "<script" not in page
    form = page.split("<form", 1)[1].split("</form>", 1)[0]
    assert 'name="look"' not in form and 'name="look"' in page  # not part of what is posted


def test_a_question_that_is_not_an_approval_keeps_the_plain_video(
    pages: ApprovalPages,  # noqa: F811
    tmp_path: Path,
) -> None:
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"0123456789")
    question = Question("Is it live?", "Look on YouTube.", (("yes", "It is live"), ("decline", "Not sure")), str)
    page = httpx.get(pages.ask(3, SHORTS, video, question)).text
    assert "class=film" in page and "class=phone" not in page


def test_an_account_name_that_could_not_be_checked_keeps_the_id_as_its_name() -> None:
    def ctx(fails: bool) -> Any:
        def account_name() -> str:
            if fails:
                raise PlatformError(ErrorKind.TRANSIENT, "timeout")
            return "Bread at home"

        return SimpleNamespace(platform=lambda _: SimpleNamespace(account_name=account_name))

    target: Any = SimpleNamespace(account_id="123", platform="youtube")
    assert _account(ctx(True), target, "YouTube") == ("123 (its name could not be checked just now)", "123", ())
    assert _account(ctx(False), target, "YouTube") == ("Bread at home", "Bread at home", ())


def test_the_page_never_names_the_folders_around_the_video(
    pages: ApprovalPages,  # noqa: F811
    tmp_path: Path,
) -> None:
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"0123456789")
    named = replace(SHORTS, file="C:\\Users\\someone\\AppData\\Local\\Temp\\pr35.mp4")
    approve = httpx.get(pages.open([Post(3, named)], video)).text
    question = Question("Is it live?", "Look.", (("yes", "It is live"), ("decline", "Not sure")), str)
    asked = httpx.get(pages.ask(4, named, video, question)).text
    for page in (approve, asked):
        assert "someone" not in page and "Won't play" not in page


def test_what_a_post_declares_is_a_list_under_its_own_label(pages: ApprovalPages, tmp_path: Path) -> None:  # noqa: F811
    page = httpx.get(pages.open([Post(3, SHORTS)], tmp_path / "none.mp4")).text
    said = "<p class=label>Declared with the post</p><ul class=also><li><span>Not made for kids</span></li></ul>"
    assert said in page


def test_a_vertical_video_fills_the_phone_and_a_wide_one_keeps_its_bands(tmp_path: Path) -> None:
    folder = tmp_path / "someone" / "videos"
    folder.mkdir(parents=True)
    video = folder / "pr35.mp4"
    video.write_bytes(b"video bytes")
    ctx = make_context(Database(tmp_path / "chain.db"), FakePlatform(), FixedClock())
    target_id = new_target(ctx, video)
    ctx.targets.write_draft(target_id, text="A caption", title="A title", tags=(), author="person", now=ctx.clock.now())
    shown = review_screen(ctx, ctx.targets.get(target_id), ZoneInfo("UTC"))
    assert shown.vertical is ctx.request_for(ctx.targets.get(target_id)).media.is_vertical
    assert 'class="shot fill"' in phone_stage([replace(SHORTS, vertical=True)], "/v")
    assert 'class="shot"' in phone_stage([replace(SHORTS, vertical=False)], "/v")


def test_the_settings_under_the_phone_name_their_network() -> None:
    page = phone_stage([TIKTOK, SHORTS], None)
    assert "</svg>TikTok</li>" in page.split("says-0", 1)[1].split("</ul>", 1)[0]
    assert "</svg>YouTube</li>" in page.split("says-1", 1)[1].split("</ul>", 1)[0]


def test_the_app_writes_the_account_by_its_handle() -> None:
    named = replace(SHORTS, account="Bread at home (@breadathome)", handle="")
    assert "@breadathome</b>" in phone_stage([named], None) and "Bread at home (" not in look(
        phone_stage([named], None), 0
    )
    tiktok = replace(TIKTOK, account="Moi (@moitesting)", handle="")
    assert "<b class=who>moitesting</b>" in phone_stage([tiktok], None)


def test_a_folder_on_this_computer_never_opens_the_phone_before_a_network() -> None:
    """Live on Dec 16: with `local` first, the phone opened on "this computer" with a folder as the account."""
    here = replace(SHORTS, network="this computer", account="~/video-chain/out", handle="")
    page = phone_stage([here, TIKTOK], None)
    assert page.index("TikTok") < page.index("this computer")
    assert 'id="look-0" checked' in page and "ui ui-0 tiktok" in page


def test_a_tiktok_draft_shows_the_video_without_the_text_it_does_not_send() -> None:
    page = phone_stage([replace(TIKTOK, drafted=True)], None)
    assert "Draft in your TikTok app" in page and "overnight" not in page.split("class=says", 1)[0]
