"""The approval page in a real browser: the person's clicks, not a request a test wrote.

On Dec 10 2026 the page refused its own buttons in every browser while every test passed, because the tests
set the `Origin` header by hand. Playwright is not a dependency of the project: continuous integration runs
this file with `uv run --with playwright pytest tests/browser`, on the Chrome the machine already has."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from videochain.frontend.approval_page import ApprovalPages

sync_api = pytest.importorskip("playwright.sync_api", reason="needs playwright: see the module's docstring")

LINES = ["Publish to local (me)", "  title:      Bread at home"]


@pytest.fixture(scope="module")
def browser() -> Iterator[Any]:
    with sync_api.sync_playwright() as playwright:
        chrome = playwright.chromium.launch(channel="chrome", headless=True)
        yield chrome
        chrome.close()


@pytest.mark.parametrize(
    ("button", "title", "approved"),
    [("Approve and allow publishing", "Approved", [(3, "abc")]), ("Not now", "Not approved", [])],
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
        tab.goto(pages.open(3, "abc", LINES, tmp_path / "none.mp4"))
        tab.get_by_role("button", name=button).click()
        assert tab.get_by_role("heading").inner_text() == title
        assert decided == approved
    finally:
        pages.close()


def test_another_site_cannot_press_approve(browser: Any, tmp_path: Path) -> None:
    """A page of another origin submits the same form at the same address: refused, and nothing approved."""
    decided: list[tuple[int, str]] = []
    pages = ApprovalPages(lambda target, digest: decided.append((target, digest)) or "")
    try:
        url = pages.open(3, "abc", LINES, tmp_path / "none.mp4")
        tab = browser.new_page()
        tab.set_content(
            f'<form method="post" action="{url}"><input name="digest" value="abc">'
            '<button name="decision" value="approve">Win a prize</button></form>'
        )
        tab.get_by_role("button").click()
        tab.wait_for_url(url)
        assert "must come from its own page" in tab.get_by_role("heading").inner_text()
        assert decided == []
    finally:
        pages.close()
