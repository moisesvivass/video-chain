"""The phone on the approval page: each network's look, with the account, the text and the main settings, a
switch that needs no script and sends nothing, and every value escaped."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

import httpx

from tests.cli.test_approval_page import clock, decided, pages, screen  # noqa: F401  (fixtures, used by name)
from videochain.frontend.approval_page import ApprovalPages, Post, Question
from videochain.frontend.page_look import LOOKS, document
from videochain.frontend.phone import phone_stage

TIKTOK = replace(screen("t"), network="TikTok", title="", text="Proof <i>overnight</i> #bread", muted=True)
REELS = replace(screen("r"), network="Instagram", title="", account="breadathome", text="Crumb shot")
SHORTS = replace(screen("s"), who="Only you", public=False, when="Friday, December 18, 2026 at 6:00 PM EST")


def look(page: str, i: int) -> str:
    return page.split(f"ui ui-{i} ", 1)[1].split('<div class="ui ', 1)[0].split("</div></div><div class=nav", 1)[0]


def test_each_network_has_its_own_look_with_the_account_and_the_text() -> None:
    page = phone_stage([TIKTOK, REELS, SHORTS], "/approve/x/video", "clip.mp4")
    tiktok, reels, shorts = look(page, 0), look(page, 1), look(page, 2)
    assert tiktok.startswith("tiktok") and "For You" in tiktok and "Proof &lt;i&gt;overnight&lt;/i&gt; #bread" in tiktok
    assert "Sound removed" in tiktok and "Original sound" not in tiktok  # what is heard, said where the app says it
    assert reels.startswith("reels") and "breadathome" in reels and "Follow" in reels and "Original audio" in reels
    assert shorts.startswith("shorts") and "Subscribe" in shorts
    assert "Bread &lt;b&gt;at&lt;/b&gt; home" in shorts and "<b>at</b>" not in page  # Shorts shows the title
    for name in ("TikTok", "Reels", "Shorts"):
        assert f"</svg>{name}</label>" in page


def test_the_main_settings_show_under_the_phone_for_each_network() -> None:
    page = phone_stage([TIKTOK, SHORTS], None, "clip.mp4")
    first, second = (page.split(f"says-{i}", 1)[1].split("</ul>", 1)[0] for i in (0, 1))
    assert "Everyone can see it" in first and "class=open" in first and "Right away" in first
    assert "Sound removed" in first and "Sound removed" not in second
    assert "Only you can see it" in second and "Friday, December 18, 2026 at 6:00 PM EST" in second
    assert "class=open" not in second


def test_the_switch_is_radio_buttons_outside_the_form_and_the_style_picks_the_look() -> None:
    page = phone_stage([TIKTOK, REELS, SHORTS], "/approve/x/video", "clip.mp4")
    assert page.count('type="radio"') == 3 and page.count(" checked>") == 1 and "<form" not in page
    assert re.findall(r'id="(look-\d)"', page) == ["look-0", "look-1", "look-2"]
    style = document("n", "t", "")
    for i in range(LOOKS):
        assert f"#look-{i}:checked ~ .phone .ui-{i}" in style and f"[for=look-{i}]" in style
    assert "<script" not in style


def test_more_networks_than_the_style_knows_show_the_first_ones() -> None:
    page = phone_stage([replace(SHORTS, digest=str(i)) for i in range(LOOKS + 2)], None, "clip.mp4")
    assert page.count('type="radio"') == LOOKS and f"ui-{LOOKS}" not in page


def test_any_other_network_gets_a_plain_look() -> None:
    page = phone_stage([replace(REELS, network="Pinterest")], None, "clip.mp4")
    assert "ui ui-0 other" in page and ">Pinterest</label>" in page and "Follow" not in page


def test_without_the_file_the_phone_still_shows_the_words() -> None:
    page = phone_stage([TIKTOK], None, "clip.mp4")
    assert "<video" not in page and "not there any more" in page and "#bread" in page


def test_the_approval_page_shows_the_phone_and_its_switch_sends_nothing(
    pages: ApprovalPages,  # noqa: F811
    tmp_path: Path,
) -> None:
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"0123456789")
    url = pages.open([Post(3, SHORTS), Post(4, REELS)], video)
    page = httpx.get(url).text
    assert "class=phone" in page and "class=shot" in page and "<script" not in page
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
