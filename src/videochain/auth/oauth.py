"""The OAuth authorization-code flow on the person's own machine: a browser, a loopback redirect, PKCE."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import secrets
import socket
import socketserver
import sys
import threading
import webbrowser
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from ..domain.errors import ErrorKind, PlatformError
from ..domain.oauth import REDIRECT_PATH, REDIRECT_PORT, OAuthSpec
from .tokens import TokenSet

TIMEOUT = timedelta(minutes=5)
TROUBLESHOOTING = "https://github.com/moisesvivass/video-chain/blob/main/docs/troubleshooting.md"

# What the browser tab says after the sign-in. The person may have started from a chat app, a desktop
# extension or a terminal, so the pages name none of them.
BACK_TO_APP = "You can close this tab and go back to the app where you started."
# not "connected": the keys are only checked after this page is shown
CONNECTED_PAGE = f"You are signed in. The last step happens in the app. {BACK_TO_APP}"

NOT_CONNECTED_PAGE = f"Not connected: no authorization came back. {BACK_TO_APP}"


def to_stderr(text: str) -> None:
    """Words for the person go to stderr, never stdout: under the MCP server stdout is the protocol's own
    channel, and one stray line there breaks the session."""
    print(text, file=sys.stderr, flush=True)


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


def _refusal(query: dict[str, str]) -> str | None:
    """The platform's reason for refusing, in the standard form (`error`) or Meta's (`error_code`, `error_message`)."""
    if "error" in query:
        return query.get("error_description") or query["error"]
    if "error_code" in query:
        return query.get("error_message") or f"error {query['error_code']}"
    return None


def wait_for_code(expected_state: str, timeout: timedelta = TIMEOUT, port: int = REDIRECT_PORT) -> str:
    """Serve the loopback redirect until the platform answers this login, and return its authorization code.

    Only a request to the callback path carrying this login's `state` ends the wait: a favicon, a stale tab or
    a silent connection is answered (or left alone on its own thread) and the wait goes on until the deadline.
    """
    answers: list[dict[str, str]] = []
    answered = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            url = urlparse(self.path)
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            if url.path != REDIRECT_PATH:
                self.send_error(404)
                return
            state, refusal = query.get("state"), _refusal(query)
            # Meta sends some errors back without the state; a refusal grants nothing, so it may end the wait
            ours = (state is not None and secrets.compare_digest(state, expected_state)) or (
                state is None and refusal is not None
            )
            if not ours:
                self._say(400, "This answer belongs to an earlier attempt. Use the tab the last `connect` opened.")
                return
            answers.append(query)
            answered.set()
            if refusal:
                self._say(200, f"Not connected: {refusal}. {BACK_TO_APP}")
            else:
                self._say(200, CONNECTED_PAGE if "code" in query else NOT_CONNECTED_PAGE)

        def _say(self, status: int, text: str) -> None:  # plain text: nothing the platform sends is rendered
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(text.encode())

        def log_message(self, format: str, *args: Any) -> None:  # never print the code in the terminal
            return

    servers = _loopback_servers(port, Handler)
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        answered.wait(timeout.total_seconds())
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()
    if not answers:
        raise PlatformError(
            ErrorKind.AUTH,
            "no answer came back from the browser in time: try again. If the network showed an error page instead "
            f"of its sign-in, look it up in {TROUBLESHOOTING}",
        )
    result = answers[0]
    refusal = _refusal(result)
    if refusal:
        raise PlatformError(ErrorKind.AUTH, f"the platform refused: {refusal}")
    if "code" not in result:
        raise PlatformError(ErrorKind.AUTH, "the browser came back without an authorization code: try again")
    return result["code"]


class _LoopbackServer(ThreadingHTTPServer):
    """HTTPServer's own bind looks the host up in reverse DNS (socket.getfqdn) before it listens. On macOS that
    lookup took over a minute (found in CI, Dec 9 2026), long enough for the browser's redirect to fail. A
    loopback server has no use for the name, so it binds without the lookup."""

    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "localhost", self.server_address[1]


class _IPv6Server(_LoopbackServer):
    address_family = socket.AF_INET6


def _loopback_servers(port: int, handler: type[BaseHTTPRequestHandler]) -> list[_LoopbackServer]:
    """Listen on 127.0.0.1 and, where the machine has it, ::1: the redirect says `localhost`, and some browsers
    resolve that to ::1 first. Loopback only, so nothing outside this computer can reach it."""
    try:
        servers = [_LoopbackServer(("127.0.0.1", port), handler)]
    except OSError as err:
        raise PlatformError(
            ErrorKind.INVALID, f"port {port} is in use: close the program using it (or an old connect) and try again"
        ) from err
    with contextlib.suppress(OSError):  # no IPv6 loopback here: 127.0.0.1 alone is enough
        servers.append(_IPv6Server(("::1", port), handler))
    return servers  # ThreadingHTTPServer serves each request on a daemon thread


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


def check_granted(spec: OAuthSpec, granted: Iterable[str]) -> None:
    """Refuse a login that did not grant every scope the chain asked for: consent screens let people untick them,
    and the chain would otherwise fail later, at publish time."""
    have = set(granted)
    missing = [scope for scope in spec.scopes if scope not in have]
    if missing:
        raise PlatformError(
            ErrorKind.AUTH, f"permission not granted: {', '.join(missing)}. Connect again and allow everything asked."
        )


def granted_in(data: dict[str, Any]) -> list[str] | None:
    """The scopes a token response says were granted (comma- or space-separated), or None when it does not say."""
    scope = data.get("scope")
    return scope.replace(",", " ").split() if isinstance(scope, str) and scope.strip() else None


def post_token(
    http: httpx.Client, spec: OAuthSpec, form: dict[str, str], client_id: str, client_secret: str | None
) -> dict[str, Any]:
    """POST to the token endpoint, with the client credentials where the platform wants them."""
    headers = {"Accept": "application/json"}
    try:
        if spec.client_auth == "basic" and client_secret:
            auth = httpx.BasicAuth(client_id, client_secret)
            response = http.post(spec.token_url, data=form, headers=headers, auth=auth)
        else:
            form = {**form, "client_secret": client_secret} if client_secret else form
            response = http.post(spec.token_url, data=form, headers=headers)
    except httpx.ConnectError as exc:  # nothing reached the platform: try again later
        host = httpx.URL(spec.token_url).host
        raise PlatformError(ErrorKind.TRANSIENT, f"cannot reach {host}: {type(exc).__name__}") from None
    except httpx.TransportError as exc:  # the platform may have renewed the token and the answer got lost
        host = httpx.URL(spec.token_url).host
        reason = f"the token request to {host} broke off ({type(exc).__name__}): if this repeats, connect again"
        raise PlatformError(ErrorKind.AUTH, reason) from None
    try:
        body = response.json()
    except ValueError:
        body = None
    data: dict[str, Any] = body if isinstance(body, dict) else {}
    if response.status_code >= 400 or ("error" in data and "access_token" not in data):
        raise _token_failure(response.status_code, _error_code(data.get("error")))
    return data


# What a person can do about each OAuth error code (RFC 6749 section 5.2), in plain words.
_TOKEN_HINTS = {
    "invalid_client": "The app's client secret (or client ID) looks wrong. Paste both again in the extension's "
    "settings, save, and connect again (in a terminal: `videochain connect NAME --new-secret`).",
    "unauthorized_client": "The app is not allowed this sign-in: check its type and settings in the developer console.",
    "invalid_grant": "The sign-in expired or was already used: connect again.",
}


def _error_code(error: object) -> str | None:
    """The OAuth error code. Meta sends an object instead, where only the words tell a wrong secret apart."""
    if isinstance(error, dict):
        return "invalid_client" if "client secret" in str(error.get("message", "")).lower() else None
    return error if isinstance(error, str) else None


def _token_failure(status: int, error: str | None) -> PlatformError:
    """A token error that says what to do. HTTP 401 without a code is a client-authentication failure."""
    code = error or ("invalid_client" if status == 401 else None)
    reason = f"the token request failed ({code or f'HTTP {status}'})"
    hint = _TOKEN_HINTS.get(code or "")
    return PlatformError(ErrorKind.AUTH, f"{reason}. {hint}" if hint else reason)


def connect(
    spec: OAuthSpec,
    client_id: str,
    client_secret: str | None,
    http: httpx.Client,
    now: Callable[[], datetime],
    open_browser: Callable[[str], object] = webbrowser.open,
    wait: Callable[[str], str] = wait_for_code,
    say: Callable[[str], object] = to_stderr,
) -> dict[str, Any]:
    """Run the whole flow and return the platform's raw token response (the adapter finishes it). `say` gets
    the words for the person (the sign-in address, in case the browser does not open)."""
    state = secrets.token_urlsafe(24)
    verifier, challenge = pkce_pair(spec.pkce)
    url = authorize_url(spec, client_id, state, challenge)
    say(f"Opening your browser to connect. If it does not open, visit:\n{url}\n")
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
    data = post_token(http, spec, form, client_id, client_secret)
    if (granted := granted_in(data)) is not None:
        check_granted(spec, granted)
    return data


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
