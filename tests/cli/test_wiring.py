"""Renewing tokens uses the same app the sign-in used: the extension form's client ID when it has one."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from videochain.auth.secrets import open_store, secret_name
from videochain.auth.tokens import TokenSet
from videochain.config.settings import load
from videochain.frontend import wiring
from videochain.frontend.onboard import enable_platform, ensure_settings
from videochain.platforms.registry import KITS
from videochain.platforms.youtube import YouTubePlatform


def renewed_with(home: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """Ask the chain for a YouTube access token when the stored one has expired; the client ID it renewed with."""
    store = open_store(home)
    stale = TokenSet("stale", "made-up-refresh", datetime(2020, 1, 1, tzinfo=UTC))
    store.set(secret_name("youtube", "youtube", "token"), stale.to_json())
    store.set(wiring.app_secret_name(KITS["youtube"]), "made-up")
    seen: list[dict[str, list[str]]] = []

    def token_endpoint(request: httpx.Request) -> httpx.Response:
        seen.append(parse_qs(request.content.decode()))
        return httpx.Response(200, json={"access_token": "fresh", "expires_in": 3600})

    monkeypatch.setattr(wiring, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(token_endpoint)))
    with wiring.chain_for(load(home)) as ctx:
        youtube = ctx.platforms["youtube"]
        assert isinstance(youtube, YouTubePlatform)
        assert youtube.tokens.access_token("youtube", "youtube") == "fresh"
    assert seen[0]["grant_type"] == ["refresh_token"]
    return seen[0]["client_id"][0]


@pytest.fixture
def home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    ensure_settings(home, {})
    enable_platform(load(home), "youtube", "old.apps.googleusercontent.com", "youtube")
    return home


def test_tokens_are_renewed_with_the_forms_client_id(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """New keys typed in the form (a recreated Google client, TikTok Sandbox to Production) must not leave
    the refresh on the old app."""
    monkeypatch.setenv("VIDEOCHAIN_YOUTUBE_CLIENT_ID", "new.apps.googleusercontent.com")
    assert renewed_with(home, monkeypatch) == "new.apps.googleusercontent.com"


@pytest.mark.parametrize("form", [None, "", "${user_config.youtube_client_id}"])
def test_without_a_form_value_the_settings_files_client_id_is_used(
    home: Path, monkeypatch: pytest.MonkeyPatch, form: str | None
) -> None:
    if form is None:
        monkeypatch.delenv("VIDEOCHAIN_YOUTUBE_CLIENT_ID", raising=False)
    else:
        monkeypatch.setenv("VIDEOCHAIN_YOUTUBE_CLIENT_ID", form)
    assert renewed_with(home, monkeypatch) == "old.apps.googleusercontent.com"
