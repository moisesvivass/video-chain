"""Connect an account: run the platform's OAuth flow in the browser and store the tokens.

Facebook and Instagram are connected together: one Meta login yields a token for each Page the person
manages and for the Instagram account linked to each Page."""

from __future__ import annotations

import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import httpx

from ..auth import oauth
from ..auth.tokens import StoredTokens, TokenSet
from ..domain.credentials import paste_problem
from ..platforms._http import Api
from ..platforms.meta import classify, granted, page_access
from ..platforms.registry import Kit
from .context import Refused


@dataclass(frozen=True)
class Connected:
    platform: str
    account_id: str
    label: str = ""


def connect(
    name: str,
    kit: Kit,
    *,
    client_id: str,
    client_secret: str | None,
    account: str,
    tokens: StoredTokens,
    http: httpx.Client,
    now: Callable[[], datetime],
    keep_secret: Callable[[str], None] | None = None,
    open_browser: Callable[[str], object] = lambda url: webbrowser.open(url),  # looked up at call time
    wait: Callable[[str], str] = lambda state: oauth.wait_for_code(state),  # looked up at call time
) -> list[Connected]:
    """Sign in and store the tokens. `keep_secret` is given for a client secret the person just pasted:
    it is checked first and kept only once the platform has accepted it, so a wrong one is never saved."""
    if keep_secret and (problem := paste_problem(client_secret or "", client_id)):
        raise Refused(f"that client secret was not saved: {problem}")
    raw = oauth.connect(kit.oauth, client_id, client_secret, http, now, open_browser, wait)
    if not kit.page_tokens:
        tokens.save(name, account, oauth.tokens_from(raw, now()))
        found = [Connected(name, account)]
    else:
        found = _connect_meta(kit, client_id, client_secret, str(raw.get("access_token", "")), tokens, http, now)
    if found and keep_secret and client_secret:
        keep_secret(client_secret)
    return found


def _connect_meta(
    kit: Kit,
    client_id: str,
    client_secret: str | None,
    short_token: str,
    tokens: StoredTokens,
    http: httpx.Client,
    now: Callable[[], datetime],
) -> list[Connected]:
    # UNVERIFIED: the long-lived exchange is documented as a GET; Graph also takes these fields as a POST form,
    # which keeps the app secret and the token out of the URL.
    exchange = {"grant_type": "fb_exchange_token", "client_id": client_id, "fb_exchange_token": short_token}
    long_token = str(oauth.post_token(http, kit.oauth, exchange, client_id, client_secret)["access_token"])
    api = Api(http, classify, now)
    oauth.check_granted(kit.oauth, granted(api, long_token))
    found: list[Connected] = []
    for page in page_access(api, long_token):
        tokens.save("facebook", page.page_id, TokenSet(page.token))
        found.append(Connected("facebook", page.page_id, page.name))
        if page.instagram_id:
            tokens.save("instagram", page.instagram_id, TokenSet(page.token))
            found.append(Connected("instagram", page.instagram_id, f"linked to {page.name}"))
    return found
