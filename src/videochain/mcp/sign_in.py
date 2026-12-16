"""Sign-in for cloud agents whose connector settings take only an address (Claude and Claude Duet, Meta Muse):
OAuth 2.1 with PKCE, served by video-chain itself. An agent names itself by the address of its own document
(`client_documents.py`, the way MCP asks since 2026-07-28) or, as before, registers.

The agent registers, then sends the person to video-chain's own allow page. That page is public (it is reached
through the tunnel), so it proves who is there the only way video-chain can: the person types the agent key
they made for that agent with `videochain agents add NAME`. The tokens it leads to belong to that agent:
revoking or remaking its key ends them at once, and every request is logged under its name.

What guards it:
- No token without an agent key typed on the allow page; a few wrong tries end the request.
- Codes live five minutes and are used once; access tokens live an hour; refresh tokens rotate on each use.
- Only hashes of tokens are stored, in `agent-sign-ins.json`, owner-only where the OS allows; a reused refresh
  token ends its whole sign-in, since one of the two holders is not the agent.
- A key is tied to the site its agent first signed in from: a page that would send it anywhere else is refused,
  so a stranger who registers their own client cannot collect the key's sign-in by luring the person there.
- Registrations are small, return only to https sites, and never push out a client that is signed in.
- The page runs no script, cannot be framed, takes no answer sent from another site, writes out hidden
  characters in the name the agent gives itself, and says where the agent will be sent back to.
"""

from __future__ import annotations

import contextlib
import html
import json
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    IdentityAssertionParams,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from ..auth.agent_keys import PREFIX as KEY_PREFIX
from ..auth.agent_keys import AgentKeys
from ..frontend.approval_page import security_headers
from ..frontend.page_look import document
from ..frontend.show import shown
from .client_documents import ClientDocumentError, ClientDocuments, is_document_address

SIGN_INS_FILE = "agent-sign-ins.json"
ALLOW_PATH = "/allow"
CODE_LIFE = 5 * 60
REQUEST_LIFE = 10 * 60
ACCESS_LIFE = 60 * 60
REFRESH_LIFE = 30 * 24 * 60 * 60
TRIES = 5  # wrong keys before an allow request ends
MAX_CLIENTS = 50  # registration is open to anyone, so the file cannot grow without end
MAX_WAITING = 3  # sign-ins one client may have waiting at a time
MAX_CLIENT_SIZE = 8 * 1024  # a registration, as stored
MAX_FORM = 8 * 1024  # an answer on the allow page
ACCESS_PREFIX, REFRESH_PREFIX = "vca_", "vcr_"


@dataclass
class _Request:
    client: OAuthClientInformationFull
    params: AuthorizationParams
    expires: float
    tries: int = TRIES


@dataclass
class _Code:
    code: AuthorizationCode
    key: str  # the hash of the agent key typed on the allow page


@dataclass
class AgentSignIn:
    """The OAuth provider the MCP SDK's routes call, plus the allow page."""

    home: Path
    issuer: str
    clock: Callable[[], float] = time.time
    requests: dict[str, _Request] = field(default_factory=dict)
    codes: dict[str, _Code] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.keys = AgentKeys(self.home)
        self.file = self.home / SIGN_INS_FILE
        self.documents = ClientDocuments(_safe_return)

    # --- storage ---------------------------------------------------------------------------------------------

    def _read(self) -> dict[str, Any]:
        data = json.loads(self.file.read_text(encoding="utf-8")) if self.file.exists() else {}
        return {part: data.get(part, {}) for part in ("clients", "tokens", "sites")}

    def _write(self, data: dict[str, Any]) -> None:
        now = self.clock()
        data["tokens"] = {h: t for h, t in data["tokens"].items() if t["expires"] > now}
        self.file.parent.mkdir(parents=True, exist_ok=True)
        temp = self.file.with_suffix(".tmp")
        temp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        with contextlib.suppress(OSError):
            temp.chmod(0o600)
        temp.replace(self.file)

    # --- clients ---------------------------------------------------------------------------------------------

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        if is_document_address(client_id):  # an agent that names itself by an address: its document says who
            try:
                return await self.documents.client(client_id)
            except ClientDocumentError:
                return None  # the sign-in stops at the library's "unknown client"
        found = self._read()["clients"].get(client_id)
        return OAuthClientInformationFull.model_validate(found) if found else None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        uris = [str(uri) for uri in client_info.redirect_uris or []]
        if not uris or len(uris) > 5 or not all(map(_safe_return, uris)):
            raise RegistrationError("invalid_redirect_uri", "give 1 to 5 https return addresses")
        stored = client_info.model_dump(mode="json", exclude_none=True)
        if len(json.dumps(stored)) > MAX_CLIENT_SIZE:
            raise RegistrationError("invalid_client_metadata", "this registration is too large")
        data = self._read()
        clients = data["clients"]
        signed_in = {t["client_id"] for t in data["tokens"].values() if t["expires"] > self.clock()}
        while len(clients) >= MAX_CLIENTS:
            idle = next((c for c in clients if c not in signed_in), None)  # the oldest first: dicts keep order
            if idle is None:
                raise RegistrationError("invalid_client_metadata", "too many agents are signed in")
            del clients[idle]
        clients[str(client_info.client_id)] = stored
        self._write(data)

    # --- the allow page --------------------------------------------------------------------------------------

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        now = self.clock()
        self.requests = {k: r for k, r in self.requests.items() if r.expires > now}
        mine = [k for k, r in self.requests.items() if r.client.client_id == client.client_id]
        for old in mine[: max(0, len(mine) - MAX_WAITING + 1)]:  # a client's newest sign-ins are the ones kept
            del self.requests[old]
        if len(self.requests) >= MAX_CLIENTS * MAX_WAITING:
            raise AuthorizeError("temporarily_unavailable", "too many sign-ins are waiting: try again later")
        ask = secrets.token_urlsafe(24)
        self.requests[ask] = _Request(client, params, now + REQUEST_LIFE)
        return f"{self.issuer}{ALLOW_PATH}?request={ask}"

    async def allow(self, request: Request) -> Response:
        """GET shows the page; POST takes the person's answer."""
        if request.method == "GET":
            ask = request.query_params.get("request", "")
            pending = self._pending(ask)
            return _page(pending, ask) if pending else _gone()
        if request.headers.get("origin", self.issuer) != self.issuer:
            return _gone("This answer came from another site, so it was not taken.", status=403)
        if int(request.headers.get("content-length") or MAX_FORM + 1) > MAX_FORM:
            return _gone("This answer is too large.", status=413)
        form = await request.form(max_files=0, max_fields=4)
        ask = str(form.get("request", ""))
        pending = self._pending(ask)
        if pending is None:
            return _gone()
        params = pending.params
        if form.get("decision") != "allow":
            del self.requests[ask]
            back = construct_redirect_uri(str(params.redirect_uri), error="access_denied", state=params.state)
            return RedirectResponse(back, status_code=303)
        key = str(form.get("key", "")).strip()
        agent = self.keys.who(key) if key.startswith(KEY_PREFIX) else None
        if agent is None:
            pending.tries -= 1
            if pending.tries <= 0:
                del self.requests[ask]
                return _gone("Too many wrong keys: this sign-in has ended. Start it again from your agent.")
            return _page(pending, ask, wrong=True)
        del self.requests[ask]
        key_hash, site = self.keys.hash_of(key), _site(str(params.redirect_uri))
        if not self._tie(agent, key_hash, site):
            return _gone(
                f"This key signs {agent} in from {self._read()['sites'][agent]['site']}, and this page would send "
                f"it to {site} instead, so it was not taken. If you moved {agent} there yourself, make it a new "
                f"key: videochain agents revoke {agent}, then videochain agents add {agent}.",
                status=403,
            )
        code = secrets.token_urlsafe(32)
        self.codes[code] = _Code(
            AuthorizationCode(
                code=code,
                scopes=params.scopes or [],
                expires_at=self.clock() + CODE_LIFE,
                client_id=str(pending.client.client_id),
                code_challenge=params.code_challenge,
                redirect_uri=params.redirect_uri,
                redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
                resource=params.resource,
                subject=agent,
            ),
            key_hash,
        )
        back = construct_redirect_uri(str(params.redirect_uri), code=code, state=params.state)
        return RedirectResponse(back, status_code=303)

    def _tie(self, agent: str, key_hash: str, site: str) -> bool:
        """Tie the agent's key to the site it signs in from, the first time; after that, only that site."""
        data = self._read()
        tied = data["sites"].get(agent)
        if tied is not None and tied["key"] == key_hash:
            return bool(tied["site"] == site)
        data["sites"][agent] = {"key": key_hash, "site": site}  # a new key starts over
        self._write(data)
        return True

    def _pending(self, ask: str) -> _Request | None:
        pending = self.requests.get(ask)
        if pending is None or pending.expires <= self.clock():
            self.requests.pop(ask, None)
            return None
        return pending

    # --- codes and tokens ------------------------------------------------------------------------------------

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        found = self.codes.get(authorization_code)
        if found is None or found.code.client_id != client.client_id or found.code.expires_at <= self.clock():
            return None
        return found.code

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthToken:
        found = self.codes.pop(authorization_code.code, None)
        if found is None:
            raise TokenError("invalid_grant", "this code was used already")
        code = found.code
        return self._issue(code.client_id, code.subject or "", found.key, code.scopes, code.resource)

    async def load_refresh_token(self, client: OAuthClientInformationFull, refresh_token: str) -> RefreshToken | None:
        used = self._read()["tokens"].get(self.keys.hash_of(refresh_token))
        if used is not None and used["kind"] == "used":
            self._forget(used["grant"])  # it came back: someone else has a copy, so the whole sign-in ends
            return None
        entry = self._live(refresh_token, "refresh")
        if entry is None or entry["client_id"] != client.client_id:
            return None
        return RefreshToken(
            token=refresh_token,
            client_id=entry["client_id"],
            scopes=entry["scopes"],
            expires_at=int(entry["expires"]),
            resource=entry.get("resource"),
            subject=entry["agent"],
        )

    async def exchange_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: RefreshToken, scopes: list[str]
    ) -> OAuthToken:
        entry = self._live(refresh_token.token, "refresh")
        if entry is None:
            raise TokenError("invalid_grant", "this sign-in has ended: connect the agent again")
        data = self._read()  # each refresh token works once: it is kept, as used, to notice a copy
        data["tokens"] = {
            h: ({**t, "kind": "used"} if h == self.keys.hash_of(refresh_token.token) else t)
            for h, t in data["tokens"].items()
            if t["grant"] != entry["grant"] or t["kind"] != "access"
        }
        self._write(data)
        return self._issue(
            entry["client_id"],
            entry["agent"],
            entry["key"],
            scopes or entry["scopes"],
            entry.get("resource"),
            grant=entry["grant"],
        )

    async def load_access_token(self, token: str) -> AccessToken | None:
        entry = self._live(token, "access")
        if entry is None:
            return None
        return AccessToken(
            token=token,
            client_id=entry["client_id"],
            scopes=entry["scopes"],
            expires_at=int(entry["expires"]),
            resource=entry.get("resource"),
            subject=entry["agent"],
        )

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        entry = self._live(token.token, "access" if isinstance(token, AccessToken) else "refresh")
        if entry is not None:
            self._forget(entry["grant"])

    async def exchange_identity_assertion(
        self, client: OAuthClientInformationFull, params: IdentityAssertionParams
    ) -> OAuthToken:
        raise TokenError("unsupported_grant_type", "video-chain signs agents in with their agent key only")

    def agent_of(self, token: str) -> str | None:
        """The agent an access token belongs to, for the HTTP gate."""
        entry = self._live(token, "access") if token.startswith(ACCESS_PREFIX) else None
        return entry["agent"] if entry else None

    def _issue(
        self, client_id: str, agent: str, key: str, scopes: list[str], resource: str | None, grant: str = ""
    ) -> OAuthToken:
        now, grant = self.clock(), grant or secrets.token_urlsafe(16)
        access = ACCESS_PREFIX + secrets.token_urlsafe(32)
        refresh = REFRESH_PREFIX + secrets.token_urlsafe(32)
        common = {"client_id": client_id, "agent": agent, "key": key, "scopes": scopes, "grant": grant}
        if resource:
            common["resource"] = resource
        data = self._read()
        data["tokens"][self.keys.hash_of(access)] = {**common, "kind": "access", "expires": now + ACCESS_LIFE}
        data["tokens"][self.keys.hash_of(refresh)] = {**common, "kind": "refresh", "expires": now + REFRESH_LIFE}
        self._write(data)
        return OAuthToken(
            access_token=access,
            token_type="Bearer",  # noqa: S106 (the token type, not a secret)
            expires_in=ACCESS_LIFE,
            refresh_token=refresh,
            scope=" ".join(scopes) or None,
        )

    def _live(self, token: str, kind: str) -> dict[str, Any] | None:
        """The stored entry of a token still in force: right kind, not expired, and its agent's key unchanged."""
        entry = self._read()["tokens"].get(self.keys.hash_of(token))
        if entry is None or entry["kind"] != kind or entry["expires"] <= self.clock():
            return None
        current = self.keys.fingerprint(entry["agent"])
        if current is None or not secrets.compare_digest(current, entry["key"]):
            return None  # the key was revoked or remade: everything signed in with it ends
        return dict(entry)

    def _forget(self, grant: str) -> None:
        data = self._read()
        data["tokens"] = {h: t for h, t in data["tokens"].items() if t["grant"] != grant}
        self._write(data)


def _e(text: str) -> str:
    return html.escape(text, quote=True)


def _safe_return(uri: str) -> bool:
    """An https return address, or one on this computer."""
    parts = urlparse(uri)
    if parts.scheme == "http":
        return parts.hostname in ("127.0.0.1", "localhost", "::1")
    return parts.scheme == "https" and bool(parts.hostname)


def _site(uri: str) -> str:
    parts = urlparse(uri)
    return f"{parts.scheme}://{parts.netloc.rsplit('@', 1)[-1]}"


def _respond(title: str, body: str, status: int = 200, *, sends_to: str = "") -> HTMLResponse:
    """`sends_to` is the site the page's form may send the browser on to: browsers hold a redirect after a form
    to the page's `form-action`, so the agent's own site has to be named there."""
    nonce = secrets.token_urlsafe(16)
    headers = security_headers(nonce)
    if sends_to:
        policy = headers["Content-Security-Policy"]
        headers["Content-Security-Policy"] = policy.replace("form-action 'self'", f"form-action 'self' {sends_to}")
    return HTMLResponse(document(nonce, title, body), status_code=status, headers=headers)


def _page(pending: _Request, ask: str, *, wrong: bool = False) -> HTMLResponse:
    client = pending.client
    name = shown((client.client_name or "").strip()[:60]) or "An agent"
    site = _site(str(pending.params.redirect_uri))
    back = urlparse(site).hostname or site
    error = (
        f"<p class=seen>That is not one of your agent keys. {pending.tries} "
        f"{'try' if pending.tries == 1 else 'tries'} left.</p>"
        if wrong
        else ""
    )
    body = (
        "<main><div class=side>"
        f'<form method="post" action="{ALLOW_PATH}"><input type=hidden name=request value="{_e(ask)}">'
        f"<h1>Let {_e(name)} use video-chain?</h1>"
        f"<p class=lead>It signs in from <strong>{_e(back)}</strong>. Allow it only if that is your agent's site.</p>"
        "<p class=lead>With a full key it could add videos from your videos folder, write their posts and ask you "
        "to approve them; with a key made <code>--read-only</code> it can only look. Nothing goes out until you "
        "press Post now on the approval page, on this computer.</p>"
        "<label class=field>The agent key you made for it, starting with vck_"
        "<input type=password name=key autocomplete=off autocapitalize=off spellcheck=false required></label>"
        f"{error}<div class=answer>"
        "<button name=decision value=allow class=yes>Allow</button>"
        "<button name=decision value=cancel class=no formnovalidate>Cancel</button></div>"
        "<p class=small>You made the key with "
        "<code>videochain agents add NAME</code>; <code>videochain agents revoke NAME</code> ends this "
        "agent's access at once.</p></form></div></main>"
    )
    return _respond(f"Let {name} use video-chain", body, sends_to=site)


def _gone(
    said: str = "This sign-in has ended or was never started. Start it again from your agent.", status: int = 410
) -> HTMLResponse:
    return _respond(
        "Sign-in ended",
        f"<main><div class=side><h1>Sign-in ended</h1><p class=lead>{_e(said)}</p></div></main>",
        status,
    )
