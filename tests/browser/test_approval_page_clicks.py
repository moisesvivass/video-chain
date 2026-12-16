"""The approval page in a real browser: the person's clicks, not a request a test wrote.

On Dec 10 2026 the page refused its own buttons in every browser while every test passed, because the tests
set the `Origin` header by hand. Playwright is not a dependency of the project: continuous integration runs
this file with `uv run --with playwright pytest tests/browser`, on the Chrome the machine already has."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from tests.cli.test_approval_page import screen

from videochain.frontend.approval_page import ApprovalPages, Post

sync_api = pytest.importorskip("playwright.sync_api", reason="needs playwright: see the module's docstring")


@pytest.fixture(scope="module")
def browser() -> Iterator[Any]:
    with sync_api.sync_playwright() as playwright:
        chrome = playwright.chromium.launch(channel="chrome", headless=True)
        yield chrome
        chrome.close()


@pytest.mark.parametrize(
    ("button", "title", "approved"),
    [("Post now", "All set", [(3, "abc")]), ("Not now", "Nothing was posted", [])],
)
def test_both_buttons_work_in_a_real_browser(
    browser: Any, tmp_path: Path, button: str, title: str, approved: list[tuple[int, str]]
) -> None:
    decided: list[tuple[int, str]] = []

    def decide(target: int, digest: str) -> str:
        decided.append((target, digest))
        return "Target 3 is approved."

    pages = ApprovalPages(decide)
    try:
        tab = browser.new_page()
        tab.goto(pages.open([Post(3, screen())], tmp_path / "none.mp4"))
        tab.get_by_role("button", name=button).click()
        assert tab.get_by_role("heading", level=1).inner_text() == title
        assert decided == approved
    finally:
        pages.close()


def test_another_site_cannot_press_approve(browser: Any, tmp_path: Path) -> None:
    """A page of another origin submits the same form at the same address: refused, and nothing approved."""
    decided: list[tuple[int, str]] = []
    pages = ApprovalPages(lambda target, digest: decided.append((target, digest)) or "")
    try:
        url = pages.open([Post(3, screen())], tmp_path / "none.mp4")
        tab = browser.new_page()
        tab.set_content(
            f'<form method="post" action="{url}"><input name="digest" value="abc">'
            '<button name="decision" value="approve">Win a prize</button></form>'
        )
        tab.get_by_role("button").click()
        tab.wait_for_url(url)
        assert "must come from its own page" in tab.get_by_role("heading", level=1).inner_text()
        assert decided == []
    finally:
        pages.close()


def test_a_network_unticked_in_a_real_browser_is_left_out(browser: Any, tmp_path: Path) -> None:
    decided: list[int] = []
    pages = ApprovalPages(lambda target, digest: decided.append(target) or "Going out.")
    try:
        posts = [Post(3, screen("aaa")), Post(4, replace(screen("bbb"), network="Instagram"))]
        tab = browser.new_page()
        tab.goto(pages.open(posts, tmp_path / "none.mp4"))
        tab.get_by_role("checkbox", name="Instagram").uncheck()
        tab.get_by_role("button", name="Post now").click()
        assert tab.get_by_role("heading", level=1).inner_text() == "All set"
        assert decided == [3]
    finally:
        pages.close()


def test_enter_on_a_network_box_approves_nothing(browser: Any, tmp_path: Path) -> None:
    """A browser sends a form on Enter, with its first button: here that would have posted everywhere."""
    decided: list[int] = []
    pages = ApprovalPages(lambda target, digest: decided.append(target) or "Going out.")
    try:
        posts = [Post(3, screen("aaa")), Post(4, replace(screen("bbb"), network="Instagram"))]
        tab = browser.new_page()
        tab.goto(pages.open(posts, tmp_path / "none.mp4"))
        tab.get_by_role("checkbox", name="Instagram").press("Enter")
        tab.wait_for_timeout(500)
        assert decided == []
        assert tab.get_by_role("button", name="Post now").is_visible()
    finally:
        pages.close()


def test_the_button_wakes_up_only_after_the_page_was_in_sight(
    browser: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("videochain.frontend.approval_page.LOOK_FIRST", 1.0)
    decided: list[int] = []
    pages = ApprovalPages(lambda target, digest: decided.append(target) or "Going out.")
    try:
        tab = browser.new_page()
        tab.goto(pages.open([Post(3, screen())], tmp_path / "none.mp4"))
        spot = tab.get_by_role("button", name="Post now").bounding_box()
        x, y = spot["x"] + spot["width"] / 2, spot["y"] + spot["height"] / 2
        tab.mouse.click(x, y)
        tab.wait_for_timeout(300)
        assert decided == [] and tab.get_by_role("button", name="Post now").is_visible()
        tab.wait_for_timeout(1200)
        tab.mouse.click(x, y)
        # A locator wait, not wait_for_function: a string predicate is eval'd in the page, which its
        # Content-Security-Policy refuses (seen on CI, Dec 12 2026, macOS and Windows).
        tab.get_by_role("heading", name="All set").wait_for()
        assert decided == [3]
    finally:
        pages.close()


def test_the_phone_switches_between_networks_with_no_script(browser: Any, tmp_path: Path) -> None:
    """A click on a network's name, or an arrow key, shows the post as that app shows it, and posts nothing."""
    decided: list[int] = []
    pages = ApprovalPages(lambda target, digest: decided.append(target) or "Going out.")
    try:
        posts = [Post(3, replace(screen("a"), network="TikTok")), Post(4, replace(screen("b"), network="Instagram"))]
        tab = browser.new_page()
        tab.goto(pages.open(posts, tmp_path / "none.mp4"))
        assert tab.locator(".ui-0").is_visible() and not tab.locator(".ui-1").is_visible()
        tab.locator("label[for=look-1]").click()
        assert tab.locator(".ui-1").is_visible() and not tab.locator(".ui-0").is_visible()
        assert tab.locator(".says-1").is_visible()
        tab.get_by_role("radio", name="Reels").press("ArrowLeft")
        assert tab.locator(".ui-0").is_visible()
        tab.get_by_text("Hide the app's buttons").click()  # a phone has no pointer to hover with
        assert not tab.locator(".ui-0").is_visible()
        assert decided == [] and tab.get_by_role("button", name="Post now").is_visible()
    finally:
        pages.close()
