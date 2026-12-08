"""The OAuth authorization-code flow on the person's own machine: a browser, a loopback redirect, PKCE."""

from __future__ import annotations

import base64
import hashlib
import secrets
import threading
import webbrowser
from collections.abc import Callable
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from ..domain.errors import ErrorKind, PlatformError
from ..domain.oauth import REDIRECT_PATH, REDIRECT_PORT, OAuthSpec
from .tokens import TokenSet

TIMEOUT = timedelta(minutes=5)


def pkce_pair(method: str | None) -> tuple[str | None, str | None]:
    """(verifier, challenge). TikTok wants the hex digest; everyone else base64url without padding."""
    if method is None:
        return None, None
    verifier = secrets.token_urlsafe(64)[:96]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = digest.hex() if method == "hex" else base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def authorize_url(spec: OAuthSpec, client_id: str, state: str, challenge: str | None) -> str:
    params = {
        spec.client_id_param: client_id,
        "redirect_uri": spec.redirect_uri,
        "response_type": "code",
        "scope": spec.scope_separator.join(spec.scopes),
        "state": state,
        **spec.authorize_params,
    }
    if challenge is not None:
        params |= {"code_challenge": challenge, "code_challenge_method": "S256"}
    return f"{spec.authorize_url}?{urlencode(params)}"


def wait_for_code(expected_state: str, timeout: timedelta = TIMEOUT, port: int = REDIRECT_PORT) -> str:
    """Serve one request on the loopback redirect and return its authorization code."""
    result: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            url = urlparse(self.path)
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            if url.path != REDIRECT_PATH:
                self.send_error(404)
                return
            result.update(query)
            ok = query.get("state") == expected_state and "code" in query
            self.send_response(200 if ok else 400)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                b"Connected. You can close this tab." if ok else b"Not connected: go back to the terminal."
            )

        def log_message(self, format: str, *args: Any) -> None:  # never print the code in the terminal
            return

    server = HTTPServer(("127.0.0.1", port), Handler)
    server.timeout = timeout.total_seconds()
    try:
        server.handle_request()
    finally:
        server.server_close()
    if "error" in result:
        raise PlatformError(
            ErrorKind.AUTH, f"the platform refused: {result.get('error_description') or result['error']}"
        )
    if result.get("state") != expected_state:
        raise PlatformError(ErrorKind.AUTH, "the browser came back without the expected state: try again")
    if "code" not in result:
        raise PlatformError(ErrorKind.AUTH, "no authorization code came back in time: try again")
    return result["code"]


def tokens_from(data: dict[str, Any], now: datetime) -> TokenSet:
    """The common token response: access_token, refresh_token, expires_in. Other fields go to `extra`."""
    if "access_token" not in data:
        raise PlatformError(ErrorKind.AUTH, "the token response had no access token")
    expires_in = data.get("expires_in")
    known = {"access_token", "refresh_token", "expires_in"}
    return TokenSet(
        access_token=str(data["access_token"]),
        refresh_token=str(data["refresh_token"]) if data.get("refresh_token") else None,
        expires_at=now + timedelta(seconds=int(expires_in)) if expires_in else None,
        extra={k: str(v) for k, v in data.items() if k not in known and isinstance(v, str | int)},
    )


def post_token(
    http: httpx.Client, spec: OAuthSpec, form: dict[str, str], client_id: str, client_secret: str | None
) -> dict[str, Any]:
    """POST to the token endpoint, with the client credentials where the platform wants them."""
    headers = {"Accept": "application/json"}
    if spec.client_auth == "basic" and client_secret:
        response = http.post(spec.token_url, data=form, headers=headers, auth=httpx.BasicAuth(client_id, client_secret))
    else:
        form = {**form, "client_secret": client_secret} if client_secret else form
        response = http.post(spec.token_url, data=form, headers=headers)
    if response.status_code >= 400:
        raise PlatformError(ErrorKind.AUTH, f"the token request failed with HTTP {response.status_code}")
    data: dict[str, Any] = response.json()
    if "error" in data and "access_token" not in data:
        raise PlatformError(ErrorKind.AUTH, f"the token request failed: {data.get('error')}")
    return data


def connect(
    spec: OAuthSpec,
    client_id: str,
    client_secret: str | None,
    http: httpx.Client,
    now: Callable[[], datetime],
    open_browser: Callable[[str], object] = webbrowser.open,
    wait: Callable[[str], str] = wait_for_code,
) -> dict[str, Any]:
    """Run the whole flow and return the platform's raw token response (the adapter finishes it)."""
    state = secrets.token_urlsafe(24)
    verifier, challenge = pkce_pair(spec.pkce)
    url = authorize_url(spec, client_id, state, challenge)
    print(f"Opening your browser to connect. If it does not open, visit:\n{url}\n")
    threading.Thread(target=open_browser, args=(url,), daemon=True).start()
    code = wait(state)
    form = {
        spec.client_id_param: client_id,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": spec.redirect_uri,
    }
    if verifier:
        form["code_verifier"] = verifier
    return post_token(http, spec, form, client_id, client_secret)


def refresh(
    spec: OAuthSpec, client_id: str, client_secret: str | None, http: httpx.Client, tokens: TokenSet, now: datetime
) -> TokenSet:
    """The standard refresh-token grant. Keeps the old refresh token when the platform does not rotate it."""
    if tokens.refresh_token is None:
        raise PlatformError(ErrorKind.AUTH, "there is no refresh token: connect again")
    form = {spec.client_id_param: client_id, "grant_type": "refresh_token", "refresh_token": tokens.refresh_token}
    fresh = tokens_from(post_token(http, spec, form, client_id, client_secret), now)
    if fresh.refresh_token is None:
        fresh = TokenSet(fresh.access_token, tokens.refresh_token, fresh.expires_at, {**tokens.extra, **fresh.extra})
    return fresh
