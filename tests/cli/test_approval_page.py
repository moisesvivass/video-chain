"""The approval page, through real HTTP on 127.0.0.1: only its own page can approve, once, the exact review."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from videochain.domain.models import Label, Problem
from videochain.frontend.approval_page import EXPIRES_AFTER, ApprovalPages, Post, Progress, Question
from videochain.frontend.screen import Screen
from videochain.services.context import HasProblems


def screen(digest: str = "abc") -> Screen:
    return Screen(
        digest=digest,
        network="YouTube",
        account="Bread at home (@breadathome)",
        who="Everyone",
        public=True,
        when="Right away",
        scheduled=False,
        muted=False,
        title="Bread <b>at</b> home",
        text="Line one\nLine two",
        tags=("bread",),
        declares=("Not made for kids",),
        unsent="",
        notes=("A note",),
        file="clip.mp4",
        options="none",
        draft=(),
    )


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def decided() -> list[tuple[int, str]]:
    return []


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def pages(decided: list[tuple[int, str]], clock: Clock) -> Iterator[ApprovalPages]:
    def decide(target: int, digest: str) -> str:
        decided.append((target, digest))
        return f"Target {target} is approved."

    pages = ApprovalPages(decide, clock=clock)
    yield pages
    pages.close()


def post(pages: ApprovalPages, url: str, origin: str | None = None, **form: str) -> httpx.Response:
    headers = {"Origin": origin if origin is not None else pages.origin}
    return httpx.post(url, data=form, headers=headers)


def test_the_page_shows_the_review_escaped_and_approves_once(
    pages: ApprovalPages, decided: list[tuple[int, str]], tmp_path: Path
) -> None:
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"0123456789")
    url = pages.open([Post(3, screen("abc123def456"))], video)
    assert url.startswith("http://127.0.0.1:")
    page = httpx.get(url)
    assert page.status_code == 200
    assert "Bread &lt;b&gt;at&lt;/b&gt; home" in page.text and "<b>at</b>" not in page.text  # never markup
    assert "<video" in page.text and "<script" not in page.text
    assert "frame-ancestors 'none'" in page.headers["Content-Security-Policy"]
    assert page.headers["Cache-Control"] == "no-store"

    done = post(pages, url, decision="approve", digest="abc123def456")
    assert "Target 3 is approved." in done.text and decided == [(3, "abc123def456")]
    assert pages.wait(url, 0) == "approve"
    again = post(pages, url, decision="approve", digest="abc123def456")  # pressed twice
    assert "All set" in again.text and len(decided) == 1
    looked = httpx.get(url)
    assert "Target 3 is approved." in looked.text and "<form" not in looked.text  # nothing left to answer


def test_the_page_names_the_account_who_sees_it_and_every_declaration(pages: ApprovalPages, tmp_path: Path) -> None:
    page = httpx.get(pages.open([Post(3, screen())], tmp_path / "none.mp4")).text
    for words in ("Ready to post on YouTube?", "Bread at home (@breadathome)", "Everyone", "Not made for kids"):
        assert words in page
    assert "class=open" in page  # a public post stands out
    quiet = replace(screen(), public=False, who="Only you", scheduled=True)
    page = httpx.get(pages.open([Post(3, quiet)], tmp_path / "none.mp4")).text
    assert "class=open" not in page and ">Schedule</button>" in page  # it does not go out on the spot


def test_another_site_cannot_approve(pages: ApprovalPages, decided: list[tuple[int, str]], tmp_path: Path) -> None:
    url = pages.open([Post(3, screen())], tmp_path / "none.mp4")
    for origin in ("https://evil.example", "null", ""):
        refused = post(pages, url, origin=origin, decision="approve", digest="abc")
        assert refused.status_code == 403
    assert decided == []


def test_a_browser_names_the_page_as_the_origin_of_its_own_form(pages: ApprovalPages, tmp_path: Path) -> None:
    """Under `no-referrer` a browser sends `Origin: null` on the page's own form, so its Approve button was
    refused (seen live on Dec 10 2026). httpx cannot show that: it sends whatever origin a test gives it."""
    page = httpx.get(pages.open([Post(3, screen())], tmp_path / "none.mp4"))
    assert page.headers["Referrer-Policy"] == "same-origin"
    assert '<meta name="referrer" content="same-origin">' in page.text and "no-referrer" not in page.text


def test_a_rebound_host_name_is_refused(pages: ApprovalPages, tmp_path: Path) -> None:
    url = pages.open([Post(3, screen())], tmp_path / "none.mp4")
    rebound = httpx.get(url, headers={"Host": "evil.example"})
    assert rebound.status_code == 421 and "Bread" not in rebound.text


def test_a_page_for_another_review_approves_nothing(
    pages: ApprovalPages, decided: list[tuple[int, str]], tmp_path: Path
) -> None:
    url = pages.open([Post(3, screen())], tmp_path / "none.mp4")
    wrong = post(pages, url, decision="approve", digest="xyz")
    assert "does not match" in wrong.text and decided == []


def test_not_now_approves_nothing(pages: ApprovalPages, decided: list[tuple[int, str]], tmp_path: Path) -> None:
    url = pages.open([Post(3, screen())], tmp_path / "none.mp4")
    declined = post(pages, url, decision="decline", digest="abc")
    assert "Nothing was posted" in declined.text and decided == []
    assert pages.wait(url, 0) is None


def test_an_unanswered_page_expires(
    pages: ApprovalPages, decided: list[tuple[int, str]], clock: Clock, tmp_path: Path
) -> None:
    url = pages.open([Post(3, screen())], tmp_path / "none.mp4")
    clock.now += EXPIRES_AFTER + 1
    late = post(pages, url, decision="approve", digest="abc")
    assert "has closed" in late.text and decided == []


def test_a_newer_page_withdraws_the_older_one(
    pages: ApprovalPages, decided: list[tuple[int, str]], tmp_path: Path
) -> None:
    old = pages.open([Post(3, screen())], tmp_path / "none.mp4")
    new = pages.open([Post(3, screen("abd"))], tmp_path / "none.mp4")
    assert "already used" in post(pages, old, decision="approve", digest="abc").text
    assert "approved" in post(pages, new, decision="approve", digest="abd").text
    assert decided == [(3, "abd")]


def test_a_refusal_from_the_chain_is_shown_and_nothing_is_approved(tmp_path: Path) -> None:
    def refuse(target: int, digest: str) -> str:
        raise ValueError("the target changed while you were reviewing it")

    pages = ApprovalPages(refuse)
    try:
        url = pages.open([Post(3, screen())], tmp_path / "none.mp4")
        answer = post(pages, url, decision="approve", digest="abc")
        assert "Not posted. The target changed" in answer.text
    finally:
        pages.close()


def test_a_rule_broken_since_the_page_opened_is_said_plainly(tmp_path: Path) -> None:
    """The rule's own words are for whoever helps: they stay under Details."""

    def broken(target: int, digest: str) -> str:
        raise HasProblems([Problem("visibility", "brand_content_toggle cannot be SELF_ONLY")])

    pages = ApprovalPages(broken)
    try:
        url = pages.open([Post(3, screen())], tmp_path / "none.mp4")
        shown, folded = post(pages, url, decision="approve", digest="abc").text.split("<details>", 1)
        assert "Not posted. It cannot go out as it is now" in shown and "SELF_ONLY" not in shown
        assert "Visibility: brand_content_toggle cannot be SELF_ONLY." in folded
    finally:
        pages.close()


def test_the_video_plays_and_seeks(pages: ApprovalPages, tmp_path: Path) -> None:
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"0123456789")
    url = pages.open([Post(3, screen())], video)
    whole = httpx.get(f"{url}/video")
    assert whole.content == b"0123456789" and whole.headers["Content-Type"] == "video/mp4"
    part = httpx.get(f"{url}/video", headers={"Range": "bytes=2-5"})
    assert part.status_code == 206 and part.content == b"2345"
    assert part.headers["Content-Range"] == "bytes 2-5/10"
    tail = httpx.get(f"{url}/video", headers={"Range": "bytes=-3"})
    assert tail.content == b"789"
    assert httpx.get(f"{url}/video", headers={"Range": "bytes=20-"}).status_code == 416


def test_an_unknown_code_shows_nothing(pages: ApprovalPages, tmp_path: Path) -> None:
    url = pages.open([Post(3, screen())], tmp_path / "none.mp4")
    guessed = url.rsplit("/", 1)[0] + "/not-the-code"
    assert httpx.get(guessed).status_code == 410


def test_a_wrong_link_does_not_use_up_the_page(pages: ApprovalPages, tmp_path: Path) -> None:
    """The person pastes a link the network does not know, reads why, goes back and pastes the right one."""

    def answer(choice: str, text: str) -> str:
        if text != "right":
            raise ValueError("no post with that link")
        return "Found it."

    question = Question("Is it there?", "Look.", (("found", "It is there"),), answer, field="Its link")
    url = pages.ask(3, screen(), tmp_path / "none.mp4", question)
    assert "Go back to try again" in post(pages, url, decision="found", digest="abc", text="wrong").text
    asked = httpx.get(url).text
    assert "Bread at home (@breadathome)" in asked  # enough to recognise the post
    assert "Right away" not in asked and "Press Not now" not in asked  # it is past approving
    assert "Found it." in post(pages, url, decision="found", digest="abc", text="right").text
    assert "already used" in httpx.get(url).text


def three(pages: ApprovalPages, tmp_path: Path) -> str:
    posts = [
        Post(3, screen("aaa")),
        Post(4, replace(screen("bbb"), network="Instagram")),
        Post(5, replace(screen("ccc"), network="TikTok", scheduled=True)),
    ]
    return pages.open(posts, tmp_path / "none.mp4")


def test_one_page_asks_about_every_network_and_each_can_be_left_out(
    pages: ApprovalPages, decided: list[tuple[int, str]], tmp_path: Path
) -> None:
    url = three(pages, tmp_path)
    page = httpx.get(url).text
    assert "Ready to post on YouTube, Instagram and TikTok?" in page and "Post and schedule" in page
    assert "Everyone will be able to see it on YouTube, Instagram and TikTok" in page  # before any scrolling
    assert page.count('type="checkbox" name="digest"') == 3 and page.count(" checked></label>") == 3
    headers = {"Origin": pages.origin}
    done = httpx.post(url, data={"decision": "approve", "digest": ["aaa", "ccc"]}, headers=headers).text
    assert decided == [(3, "aaa"), (5, "ccc")]
    assert "Target 3 is approved." in done and "Skipped." in done


def test_no_network_ticked_approves_nothing_and_the_page_still_works(
    pages: ApprovalPages, decided: list[tuple[int, str]], tmp_path: Path
) -> None:
    url = three(pages, tmp_path)
    headers = {"Origin": pages.origin}
    assert "switch on at least one" in httpx.post(url, data={"decision": "approve"}, headers=headers).text
    assert decided == [] and "Ready to post on" in httpx.get(url).text


def test_a_code_the_page_did_not_show_approves_none_of_them(
    pages: ApprovalPages, decided: list[tuple[int, str]], tmp_path: Path
) -> None:
    url = three(pages, tmp_path)
    data = {"decision": "approve", "digest": ["aaa", "xyz"]}
    assert "does not match" in httpx.post(url, data=data, headers={"Origin": pages.origin}).text and decided == []


def test_one_network_refused_does_not_stop_the_others(tmp_path: Path) -> None:
    def decide(target: int, digest: str) -> str:
        if target == 4:
            raise ValueError("the target changed while you were reviewing it")
        return "It is going out now."

    pages = ApprovalPages(decide)
    try:
        url = three(pages, tmp_path)
        data = {"decision": "approve", "digest": ["aaa", "bbb", "ccc"]}
        done = httpx.post(url, data=data, headers={"Origin": pages.origin}).text
        assert "Not posted. The target changed" in done and "Almost everything is out" in done
        assert done.count("It is going out now.") == 2
    finally:
        pages.close()


def test_a_new_page_about_one_network_withdraws_the_page_about_all(
    pages: ApprovalPages, decided: list[tuple[int, str]], tmp_path: Path
) -> None:
    old = three(pages, tmp_path)
    pages.open([Post(4, screen("new"))], tmp_path / "none.mp4")
    assert httpx.get(old).status_code == 410 and decided == []


def test_after_the_yes_the_page_follows_each_post_until_it_is_out(clock: Clock, tmp_path: Path) -> None:
    """The person used to go back to the chat to ask for the links."""
    now = {3: Progress("working", "Uploading"), 4: Progress("working", "Uploading")}
    asked: list[int] = []

    def progress(target: int) -> Progress:
        asked.append(target)
        return now[target]

    pages = ApprovalPages(lambda target, digest: "posting now.", clock=clock, progress=progress)
    try:
        url = pages.open(
            [Post(3, screen("aaa")), Post(4, replace(screen("bbb"), network="TikTok"))], tmp_path / "x.mp4"
        )
        data = {"decision": "approve", "digest": ["aaa", "bbb"]}
        first = httpx.post(url, data=data, headers={"Origin": pages.origin}).text
        assert "Posting your video" in first and 'http-equiv="refresh"' in first
        now[3] = Progress("done", "It is posted.", "https://www.youtube.com/watch?v=x")
        second = httpx.get(url).text
        assert 'href="https://www.youtube.com/watch?v=x"' in second and 'http-equiv="refresh"' in second
        now[4] = Progress("done", "It is in your TikTok app.", "javascript:alert(1)", paste="Hi <b>you</b> #test")
        last = httpx.get(url).text
        assert "All set" in last and 'http-equiv="refresh"' not in last  # it stops asking once everything ended
        assert "javascript:" not in last  # only a web address is a link
        assert "<p class=paste>Hi &lt;b&gt;you&lt;/b&gt; #test</p>" in last  # a draft's text to paste, escaped
        assert asked.count(3) == 2
        clock.now += EXPIRES_AFTER + 1
        assert httpx.get(url).status_code == 410
    finally:
        pages.close()


def test_a_public_post_is_said_next_to_the_button(pages: ApprovalPages, tmp_path: Path) -> None:
    """On a phone the button is in sight before the network that is public."""
    posts = [
        Post(3, replace(screen("aaa"), public=False, who="Only you")),
        Post(4, replace(screen("bbb"), network="TikTok")),
    ]
    page = httpx.get(pages.open(posts, tmp_path / "none.mp4")).text
    assert "Everyone will be able to see it on TikTok<" in page.split("class=answer>", 1)[1].split("<button", 1)[0]


def test_pressing_twice_shows_the_posts_and_approves_once(tmp_path: Path) -> None:
    """The browser shows the answer to the last press: it used to say that nothing was posted."""
    decided: list[int] = []
    deciding = threading.Event()

    def decide(target: int, digest: str) -> str:
        decided.append(target)
        deciding.set()
        time.sleep(0.5)
        return "Going out."

    pages = ApprovalPages(decide)
    try:
        url = pages.open([Post(3, screen("aaa"))], tmp_path / "x.mp4")
        first = threading.Thread(target=post, args=(pages, url), kwargs={"decision": "approve", "digest": "aaa"})
        first.start()
        assert deciding.wait(5)
        second = post(pages, url, decision="approve", digest="aaa").text
        first.join()
        assert "All set" in second and "Going out." in second and decided == [3]
    finally:
        pages.close()


def test_the_page_lives_as_long_as_the_upload(clock: Clock, tmp_path: Path) -> None:
    pages = ApprovalPages(lambda *_: "posting.", clock=clock, progress=lambda _: Progress("working", "Uploading"))
    try:
        url = pages.open([Post(3, screen("aaa"))], tmp_path / "x.mp4")
        post(pages, url, decision="approve", digest="aaa")
        for _ in range(3):
            clock.now += EXPIRES_AFTER - 60
            assert "Posting your video" in httpx.get(url).text
    finally:
        pages.close()


def test_a_click_that_lands_as_the_page_opens_posts_nothing(
    pages: ApprovalPages, clock: Clock, decided: list[tuple[int, str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The page opens by itself, so it can appear under the mouse of somebody about to click elsewhere."""
    monkeypatch.setattr("videochain.frontend.approval_page.LOOK_FIRST", 1.0)
    url = pages.open([Post(3, screen("aaa"))], tmp_path / "x.mp4")
    post(pages, url, decision="approve", digest="aaa")  # before any browser got the page
    httpx.get(url)
    clock.now += 0.9
    early = post(pages, url, decision="approve", digest="aaa")
    assert "Ready to post on YouTube?" in early.text and decided == []
    clock.now += 0.2
    assert "All set" in post(pages, url, decision="approve", digest="aaa").text and decided == [(3, "aaa")]


def test_a_web_address_in_a_declaration_becomes_a_link_and_nothing_else_does(
    pages: ApprovalPages, tmp_path: Path
) -> None:
    """TikTok's consent line names its terms: the person can open them. Only a network's terms page in brackets
    turns into a link; anything else stays text."""
    said = (
        "By posting, you agree to TikTok's Music Usage Confirmation (https://www.tiktok.com/legal/x/en)",
        'Odd (http://plain.example) and <a href="https://evil.example">x</a> (javascript:alert(1))',
        "It goes on the board x (https://phish.example/login)",  # an option an agent set: never a link
    )
    page = httpx.get(pages.open([Post(3, replace(screen(), declares=said))], tmp_path / "none.mp4")).text
    assert '(<a href="https://www.tiktok.com/legal/x/en" target="_blank" rel="noopener noreferrer">read it</a>)' in page
    assert page.count("<a href=") == 1 and "(http://plain.example)" in page and "&lt;a href=" in page
    assert "(https://phish.example/login)" in page


def test_a_label_printed_on_the_post_stands_out(pages: ApprovalPages, tmp_path: Path) -> None:
    said = (Label("Promotes your own business: TikTok labels it 'Promotional content'"), "Comments are on")
    page = httpx.get(pages.open([Post(3, replace(screen(), declares=said))], tmp_path / "none.mp4")).text
    assert (
        "<li><span class=shown>Promotes your own business" in page and "<li><span>Comments are on</span></li>" in page
    )
