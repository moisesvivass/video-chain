import base64
import hashlib
import socket
import threading
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from tests.factories import NOW
from videochain.auth import oauth
from videochain.auth.tokens import TokenSet
from videochain.domain.errors import PlatformError
from videochain.domain.oauth import OAuthSpec

SPEC = OAuthSpec(
    authorize_url="https://auth.example/authorize", token_url="https://auth.example/token", scopes=("a", "b")
)
TIKTOK = OAuthSpec(
    authorize_url="https://www.tiktok.com/v2/auth/authorize/",
    token_url="https://open.tiktokapis.com/v2/oauth/token/",
    scopes=("user.info.basic", "video.publish"),
    pkce="hex",
    client_id_param="client_key",
    scope_separator=",",
)


def test_pkce_s256_is_base64url_of_the_sha256() -> None:
    verifier, challenge = oauth.pkce_pair("S256")
    assert verifier is not None
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert challenge == expected


def test_pkce_hex_for_tiktok() -> None:
    verifier, challenge = oauth.pkce_pair("hex")
    assert verifier is not None
    assert challenge == hashlib.sha256(verifier.encode()).hexdigest()


def test_authorize_url_uses_the_platform_names() -> None:
    query = parse_qs(urlparse(oauth.authorize_url(TIKTOK, "key1", "st", "ch")).query)
    assert query["client_key"] == ["key1"]
    assert query["scope"] == ["user.info.basic,video.publish"]
    assert query["redirect_uri"] == ["http://localhost:8765/callback"]
    assert query["code_challenge_method"] == ["S256"]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def hit_later(url: str) -> None:
    def go() -> None:
        for _ in range(50):
            try:
                httpx.get(url, timeout=2)
                return
            except httpx.ConnectError:
                threading.Event().wait(0.05)

    threading.Thread(target=go, daemon=True).start()


def test_the_loopback_server_returns_the_code() -> None:
    port = free_port()
    hit_later(f"http://127.0.0.1:{port}/callback?code=C1&state=S1")
    assert oauth.wait_for_code("S1", port=port) == "C1"


def test_the_loopback_server_rejects_a_wrong_state() -> None:
    port = free_port()
    hit_later(f"http://127.0.0.1:{port}/callback?code=C1&state=EVIL")
    with pytest.raises(PlatformError, match="expected state"):
        oauth.wait_for_code("S1", port=port)


def token_server(seen: list[dict[str, Any]], body: dict[str, Any]) -> httpx.Client:
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append({k: v[0] for k, v in parse_qs(request.content.decode()).items()})
        return httpx.Response(200, json=body)

    return httpx.Client(transport=httpx.MockTransport(handle))


def test_connect_exchanges_the_code_with_the_verifier() -> None:
    seen: list[dict[str, Any]] = []
    http = token_server(seen, {"access_token": "A", "refresh_token": "R", "expires_in": 3600})
    data = oauth.connect(
        SPEC, "cid", "csecret", http, lambda: NOW, open_browser=lambda url: None, wait=lambda state: "CODE"
    )
    assert data["access_token"] == "A"
    form = seen[0]
    assert (form["code"], form["grant_type"], form["client_secret"]) == ("CODE", "authorization_code", "csecret")
    assert len(form["code_verifier"]) >= 43


def test_tokens_from_reads_expiry_and_extras() -> None:
    tokens = oauth.tokens_from({"access_token": "A", "expires_in": 60, "open_id": "u1"}, NOW)
    assert tokens.expires_at is not None
    assert (tokens.expires_at - NOW).total_seconds() == 60
    assert tokens.extra == {"open_id": "u1"}


def test_refresh_keeps_the_old_refresh_token_when_not_rotated() -> None:
    seen: list[dict[str, Any]] = []
    http = token_server(seen, {"access_token": "A2", "expires_in": 3600})
    fresh = oauth.refresh(SPEC, "cid", None, http, TokenSet("A1", "R1", NOW), NOW)
    assert (fresh.access_token, fresh.refresh_token) == ("A2", "R1")
    assert seen[0]["grant_type"] == "refresh_token"


def test_a_token_error_never_echoes_the_response_body() -> None:
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(400, json={"secret": "SENTINEL"})))
    with pytest.raises(PlatformError) as err:
        oauth.post_token(http, SPEC, {}, "cid", "SENTINEL-SECRET")
    assert "SENTINEL" not in str(err.value)
