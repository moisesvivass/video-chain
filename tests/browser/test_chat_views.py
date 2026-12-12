"""The screens inside the chat in a real browser, inside a stand-in for a chat app: a page that frames the view
in a sandbox the way MCP Apps hosts do, answers its handshake and hands it a tool's answer. It checks what a
person sees and every message the view sends back.

Playwright is not a dependency of the project: run this file with `uv run --with playwright pytest tests/browser`,
on the Chrome the machine already has."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest

from videochain.frontend.chat_views import DASHBOARD, LOOKS_RIGHT, POST_CARD, view_document

sync_api = pytest.importorskip("playwright.sync_api", reason="needs playwright: see the module's docstring")

HOST = """<!doctype html><html><body style="margin:0;width:560px">
<iframe id="view" sandbox="allow-scripts" style="border:0;width:560px;height:200px"></iframe>
<script>
window.sent = [];
const frame = document.getElementById("view");
window.addEventListener("message", (event) => {
  if (event.source !== frame.contentWindow) return;
  const m = event.data; window.sent.push(m);
  const reply = (result) => frame.contentWindow.postMessage({ jsonrpc: "2.0", id: m.id, result }, "*");
  if (m.method === "ui/initialize") reply({ protocolVersion: "2026-01-26", hostInfo: { name: "stand-in", version: "1" },
    hostCapabilities: { openLinks: {} }, hostContext: { theme: window.THEME, displayMode: "inline" } });
  else if (m.method === "ui/notifications/initialized")
    frame.contentWindow.postMessage(
      { jsonrpc: "2.0", method: "ui/notifications/tool-result", params: window.RESULT }, "*");
  else if (m.method === "ui/notifications/size-changed") frame.style.height = m.params.height + "px";
  else if (m.id !== undefined) reply({});
});
frame.srcdoc = window.DOCUMENT;
</script></body></html>"""

CHAT = "http://chat.test/"  # never reaches the network: the tab answers it itself
SNEAKY = '<img src=x onerror="parent.sneaked=1">'
CARD = {
    "view": "post",
    "video": "bread.mp4",
    "posts": [
        {
            "target": 1,
            "platform": "youtube",
            "network": "YouTube",
            "group": "needs",
            "state": "Waiting for your approval",
            "drafted": True,
            "link": "",
            "account": "Moi Bakes",
            "who": "Only you",
            "public": False,
            "when": "Right away",
            "muted": False,
            "title": SNEAKY,
            "text": "Crust and crumb",
            "tags": ["bread"],
            "problems": [],
        },
        {
            "target": 2,
            "platform": "instagram",
            "network": "Instagram",
            "group": "posted",
            "state": "Posted",
            "drafted": False,
            "link": "https://www.instagram.com/reel/abc/",
            "account": "moibakes",
            "who": "Everyone",
            "public": True,
            "when": "Right away",
            "muted": True,
            "title": "",
            "text": "Bread at home #bread",
            "tags": [],
            "problems": [],
        },
    ],
}
BOARD = {
    "view": "dashboard",
    "counts": {"needs": 1, "going": 0, "posted": 1},
    "videos": [
        {
            "post": 1,
            "video": "bread.mp4",
            "targets": [
                {
                    "target": 2,
                    "platform": "instagram",
                    "network": "Instagram",
                    "group": "posted",
                    "state": "Posted",
                    "when": "",
                    "title": "Bread at home",
                    "link": "https://www.instagram.com/reel/abc/",
                }
            ],
        }
    ],
}


@pytest.fixture(scope="module")
def browser() -> Iterator[Any]:
    with sync_api.sync_playwright() as playwright:
        chrome = playwright.chromium.launch(channel="chrome", headless=True)
        yield chrome
        chrome.close()


def shown(browser: Any, uri: str, data: dict[str, Any], theme: str = "light") -> tuple[Any, Any]:
    """The view, framed by the stand-in, once it has drawn `data`. Returns the tab and the view's frame."""
    tab = browser.new_page()
    result = {"content": [{"type": "text", "text": "the same, as text"}], "structuredContent": data}
    setup = json.dumps({"DOCUMENT": view_document(uri), "RESULT": result, "THEME": theme})
    tab.add_init_script(f"Object.assign(window, {setup});")
    tab.route(CHAT, lambda route: route.fulfill(body=HOST, content_type="text/html"))
    tab.goto(CHAT)  # a page with an address: Chrome closes a blank page that frames a sandboxed document
    view = tab.frame_locator("#view")
    view.locator("section").first.wait_for()
    return tab, view


def sent(tab: Any, method: str) -> list[dict[str, Any]]:
    return [m for m in tab.evaluate("window.sent") if m.get("method") == method]


def test_the_card_shows_each_network_post_as_text(browser: Any) -> None:
    tab, view = shown(browser, POST_CARD, CARD)
    assert view.get_by_text("Moi Bakes").is_visible() and view.get_by_text("Crust and crumb").is_visible()
    assert view.get_by_text(SNEAKY).is_visible()  # a title that looks like markup stays text
    assert tab.evaluate("window.sneaked") is None
    assert view.get_by_text("#bread", exact=True).is_visible() and view.get_by_text("Sound removed").is_visible()
    assert sent(tab, "ui/notifications/size-changed")  # the chat app learns how tall it is


def test_looks_right_says_so_in_the_chat_and_approves_nothing(browser: Any) -> None:
    tab, view = shown(browser, POST_CARD, CARD)
    view.get_by_role("button", name="Looks right, ask me to approve").click()
    view.get_by_role("button", name="Sent to the chat").wait_for()
    (message,) = sent(tab, "ui/message")
    assert message["params"] == {"role": "user", "content": [{"type": "text", "text": LOOKS_RIGHT}]}
    assert not sent(tab, "tools/call")


def test_a_card_with_a_problem_offers_no_approval(browser: Any) -> None:
    broken = json.loads(json.dumps(CARD))
    broken["posts"][0]["problems"] = ["account: you are not signed in to YouTube"]
    _, view = shown(browser, POST_CARD, broken)
    assert view.get_by_text("account: you are not signed in to YouTube").is_visible()
    assert view.get_by_role("button", name="Looks right, ask me to approve").count() == 0


def test_the_dashboard_counts_and_opens_links_through_the_chat_app(browser: Any) -> None:
    tab, view = shown(browser, DASHBOARD, BOARD, theme="dark")
    assert view.locator(".tile.needs b").inner_text() == "1"
    assert view.get_by_text("Bread at home").is_visible()
    view.get_by_role("button", name="Open").click()
    tab.wait_for_function("window.sent.some((m) => m.method === 'ui/open-link')")
    (link,) = sent(tab, "ui/open-link")
    assert link["params"] == {"url": "https://www.instagram.com/reel/abc/"}
    assert view.locator("html").get_attribute("data-theme") == "dark"


def test_a_failed_network_does_not_hold_back_the_others(browser: Any) -> None:
    mixed = json.loads(json.dumps(CARD))
    mixed["posts"][1].update(group="needs", state="Not posted", drafted=False, problems=["the upload was refused"])
    _, view = shown(browser, POST_CARD, mixed)
    assert view.get_by_text("the upload was refused").is_visible()
    assert view.get_by_role("button", name="Looks right, ask me to approve").count() == 1
