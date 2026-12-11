"""Signing an agent in, in a real browser: after Allow the browser must reach the agent's own site.

Browsers apply the page's `form-action` to the redirect that follows a form, which a test client ignores. So
this runs the whole way in Chrome: the agent's address, the allow page, the key typed in, and the way back
with the code. Run with `uv run --with playwright pytest tests/browser`, as the other browser tests."""

from __future__ import annotations

import base64
import hashlib
import secrets
import socket
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import httpx
import pytest
from tests.mcp_server.test_http import serving

sync_api = pytest.importorskip("playwright.sync_api", reason="needs playwright: see the module's docstring")


@pytest.fixture(scope="module")
def browser() -> Iterator[Any]:
    with sync_api.sync_playwright() as playwright:
        chrome = playwright.chromium.launch(channel="chrome", headless=True)
        yield chrome
        chrome.close()


class _Back(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("content-type", "text/plain")
        self.end_headers()
        self.wfile.write(b"back at the agent")

    def log_message(self, *_: object) -> None:
        pass


@pytest.fixture
def agent_site() -> Iterator[str]:
    """The agent's own site, on another origin than video-chain: where the code must arrive."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = HTTPServer(("127.0.0.1", port), _Back)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://localhost:{port}/cb"
    server.shutdown()


@pytest.mark.parametrize(("button", "back"), [("Allow", "code"), ("Cancel", "error")])
def test_after_the_answer_the_browser_reaches_the_agent(
    browser: Any, home: Path, agent_site: str, button: str, back: str
) -> None:
    with serving(home) as (url, key):
        base = url.removesuffix("/mcp")
        client = httpx.post(
            f"{base}/register",
            json={"redirect_uris": [agent_site], "client_name": "Claude", "token_endpoint_auth_method": "none"},
        ).json()
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        query = {
            "response_type": "code",
            "client_id": client["client_id"],
            "redirect_uri": agent_site,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": "s1",
        }
        page = browser.new_page()
        try:
            page.goto(f"{base}/authorize?{urlencode(query)}")
            page.fill("input[name=key]", key)
            page.click(f"button:has-text('{button}')")
            page.wait_for_url(f"{agent_site}?*", timeout=10_000)
            arrived = parse_qs(urlparse(page.url).query)
        finally:
            page.close()
    assert back in arrived and arrived["state"] == ["s1"]
