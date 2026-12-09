from __future__ import annotations

import base64
from collections.abc import Callable
from urllib.parse import parse_qs

import httpx
import pytest

from tests.factories import NOW
from tests.fakes import FixedClock, MemoryStore
from videochain.auth import oauth
from videochain.auth.tokens import StoredTokens
from videochain.domain.errors import ErrorKind, PlatformError
from videochain.platforms.meta import GRAPH
from videochain.platforms.registry import KITS
from videochain.services.connect import connect
from videochain.services.context import Refused

SECRET = "SENTINEL-CLIENT-SECRET"


def server(routes: dict[str, Callable[[httpx.Request], httpx.Response]], seen: list[httpx.Request]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        for prefix, reply in routes.items():
            if str(request.url).startswith(prefix):
                return reply(request)
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler))


def run(
    name: str,
    http: httpx.Client,
    store: MemoryStore,
    account: str = "me",
    *,
    secret: str = SECRET,
    keep_secret: Callable[[str], None] | None = None,
) -> list[tuple[str, str]]:
    tokens = StoredTokens(store, FixedClock(), {})
    found = connect(
        name,
        KITS[name],
        client_id="cid",
        client_secret=secret,
        account=account,
        tokens=tokens,
        http=http,
        now=lambda: NOW,
        open_browser=lambda url: None,
        wait=lambda state: "the-code",
        keep_secret=keep_secret,
    )
    return [(c.platform, c.account_id) for c in found]


def form(request: httpx.Request) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(request.content.decode()).items()}


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("youtube", {"access_type": "offline", "prompt": "consent"}),  # else no refresh token on a second login
        ("facebook", {"auth_type": "rerequest"}),  # else a permission declined once is never asked again
    ],
)
def test_the_login_asks_for_consent_again(name: str, expected: dict[str, str]) -> None:
    query = parse_qs(oauth.authorize_url(KITS[name].oauth, "cid", "st", None).split("?", 1)[1])
    assert expected.items() <= {k: v[0] for k, v in query.items()}.items()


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


def meta_token(request: httpx.Request) -> httpx.Response:
    grant = form(request)["grant_type"]
    return httpx.Response(200, json={"access_token": "SHORT" if grant == "authorization_code" else "LONG"})


def permissions(*names: str, declined: str = "") -> Callable[[httpx.Request], httpx.Response]:
    rows = [{"permission": n, "status": "granted"} for n in names]
    rows += [{"permission": declined, "status": "declined"}] if declined else []
    return lambda request: httpx.Response(200, json={"data": rows})


ALL_META = KITS["facebook"].oauth.scopes


def test_meta_refuses_a_login_that_declined_a_permission() -> None:
    granted = permissions(*ALL_META[1:], declined=ALL_META[0])
    routes = {KITS["facebook"].oauth.token_url: meta_token, f"{GRAPH}/me/permissions": granted}
    store = MemoryStore()
    with pytest.raises(PlatformError) as err:
        run("facebook", server(routes, []), store)
    assert err.value.kind is ErrorKind.AUTH and ALL_META[0] in err.value.reason
    assert store.values == {}


def test_meta_stores_a_page_token_for_each_page_and_its_instagram_account() -> None:
    seen: list[httpx.Request] = []

    accounts = {
        "data": [
            {"id": "111", "name": "My Page", "access_token": "PAGE1", "instagram_business_account": {"id": "999"}},
            {"id": "222", "name": "Other", "access_token": "PAGE2"},
        ]
    }
    routes = {
        KITS["facebook"].oauth.token_url: meta_token,
        f"{GRAPH}/me/permissions": permissions(*ALL_META),
        f"{GRAPH}/me/accounts": lambda r: httpx.Response(200, json=accounts),
    }
    http = server(routes, seen)
    store = MemoryStore()
    found = run("instagram", http, store)
    assert found == [("facebook", "111"), ("instagram", "999"), ("facebook", "222")]
    assert {"facebook:111:token", "instagram:999:token", "facebook:222:token"} <= set(store.values)
    me_accounts = seen[-1]
    assert me_accounts.headers["authorization"] == "Bearer LONG"
    assert "LONG" not in str(me_accounts.url) and SECRET not in str(me_accounts.url)
    assert all(SECRET not in str(r.url) for r in seen)


def test_a_new_client_secret_is_kept_only_once_the_platform_accepts_it() -> None:
    kept: list[str] = []
    token = {
        "access_token": "a",
        "refresh_token": "r",
        "expires_in": 3600,
        "scope": " ".join(KITS["youtube"].oauth.scopes),
    }
    accepts = server({KITS["youtube"].oauth.token_url: lambda r: httpx.Response(200, json=token)}, [])
    run("youtube", accepts, MemoryStore(), keep_secret=kept.append)
    assert kept == [SECRET]

    kept.clear()
    refuses = server(
        {KITS["youtube"].oauth.token_url: lambda r: httpx.Response(401, json={"error": "invalid_client"})}, []
    )
    with pytest.raises(PlatformError):
        run("youtube", refuses, MemoryStore(), keep_secret=kept.append)
    assert kept == []


@pytest.mark.parametrize(("pasted", "says"), [("", "nothing"), ("cid", "client ID"), ("a b", "spaces")])
def test_a_mispasted_secret_is_refused_before_any_sign_in(pasted: str, says: str) -> None:
    seen: list[httpx.Request] = []
    with pytest.raises(Refused, match=says):
        run("youtube", server({}, seen), MemoryStore(), secret=pasted, keep_secret=lambda _s: None)
    assert seen == []
