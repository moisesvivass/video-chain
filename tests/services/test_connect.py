from __future__ import annotations

import base64
from collections.abc import Callable
from urllib.parse import parse_qs

import httpx

from tests.factories import NOW
from tests.fakes import FixedClock, MemoryStore
from videochain.auth.tokens import StoredTokens
from videochain.platforms.registry import KITS
from videochain.services.connect import connect

SECRET = "SENTINEL-CLIENT-SECRET"


def server(routes: dict[str, Callable[[httpx.Request], httpx.Response]], seen: list[httpx.Request]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        for prefix, reply in routes.items():
            if str(request.url).startswith(prefix):
                return reply(request)
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler))


def run(name: str, http: httpx.Client, store: MemoryStore, account: str = "me") -> list[tuple[str, str]]:
    tokens = StoredTokens(store, FixedClock(), {})
    found = connect(
        name,
        KITS[name],
        client_id="cid",
        client_secret=SECRET,
        account=account,
        tokens=tokens,
        http=http,
        now=lambda: NOW,
        open_browser=lambda url: None,
        wait=lambda state: "the-code",
    )
    return [(c.platform, c.account_id) for c in found]


def form(request: httpx.Request) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(request.content.decode()).items()}


def test_youtube_stores_its_tokens_under_the_account(tmp_path: object) -> None:
    seen: list[httpx.Request] = []
    token = {"access_token": "A", "refresh_token": "R", "expires_in": 3600}
    http = server({KITS["youtube"].oauth.token_url: lambda r: httpx.Response(200, json=token)}, seen)
    store = MemoryStore()
    assert run("youtube", http, store) == [("youtube", "me")]
    assert "youtube:me:token" in store.values
    sent = form(seen[0])
    assert sent["code"] == "the-code" and "code_verifier" in sent and sent["client_secret"] == SECRET


def test_pinterest_sends_the_client_secret_as_basic_auth_only() -> None:
    seen: list[httpx.Request] = []
    http = server({KITS["pinterest"].oauth.token_url: lambda r: httpx.Response(200, json={"access_token": "A"})}, seen)
    run("pinterest", http, MemoryStore())
    expected = "Basic " + base64.b64encode(f"cid:{SECRET}".encode()).decode()
    assert seen[0].headers["authorization"] == expected
    assert SECRET not in seen[0].content.decode()


def test_meta_stores_a_page_token_for_each_page_and_its_instagram_account() -> None:
    seen: list[httpx.Request] = []
    token_url = KITS["facebook"].oauth.token_url

    def token(request: httpx.Request) -> httpx.Response:
        grant = form(request)["grant_type"]
        return httpx.Response(200, json={"access_token": "SHORT" if grant == "authorization_code" else "LONG"})

    accounts = {
        "data": [
            {"id": "111", "name": "My Page", "access_token": "PAGE1", "instagram_business_account": {"id": "999"}},
            {"id": "222", "name": "Other", "access_token": "PAGE2"},
        ]
    }
    http = server({token_url: token, "https://graph.facebook.com/": lambda r: httpx.Response(200, json=accounts)}, seen)
    store = MemoryStore()
    found = run("instagram", http, store)
    assert found == [("facebook", "111"), ("instagram", "999"), ("facebook", "222")]
    assert {"facebook:111:token", "instagram:999:token", "facebook:222:token"} <= set(store.values)
    me_accounts = seen[-1]
    assert me_accounts.headers["authorization"] == "Bearer LONG"
    assert "LONG" not in str(me_accounts.url) and SECRET not in str(me_accounts.url)
    assert all(SECRET not in str(r.url) for r in seen)
