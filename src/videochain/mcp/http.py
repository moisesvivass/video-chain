"""The MCP server over Streamable HTTP, for agents that run in the cloud (Claude Duet and custom connectors,
Meta Muse, Grok, Manus, Poke, Lindy and others) or on another computer.

It listens on 127.0.0.1 only. A cloud agent reaches it through a tunnel the person runs (see
docs/agents/http-mode.md), and every request must carry one of the person's agent keys as a bearer token, or
a token from signing the agent in (`sign_in`), which needs that same key once, on video-chain's allow page.

What guards it:
- An agent key on every request, checked in constant time against stored hashes; one key per agent, each
  revocable alone. A missing or wrong key gets 401 and nothing else.
- Host checking against DNS rebinding: only 127.0.0.1, localhost and the public name the person gives.
- A rate limit per key, so a looping agent cannot hammer the networks' APIs or the person's quota; and per
  address for the sign-in pages and for requests without a key, so a stranger cannot crowd out the agents.
- Every answer to a sign-in names video-chain as its issuer (`iss`, RFC 9207, which MCP asks for since
  2026-07-28), so an agent signed in to several places is never handed a code from the wrong one.
- An audit line per request (time, agent, method, path, status, MCP protocol version), with no bodies, keys or
  content.
- Approval stays with the person: the agent's `approve` call opens the approval page on this computer. Only
  an agent the person trusts with cards (`videochain agents trust NAME`) gets the card instead, shown by its
  app in their chat: the holder of a key could answer its own card, so that trust is the person's to give.
- A key reaches only the videos folder, and cannot start a sign-in (`remote` in `server.build`).
"""

from __future__ import annotations

import json
import re
import time
from collections import deque
from collections.abc import Awaitable, Callable, MutableMapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from ..auth.agent_keys import AgentKeys
from .caller import AGENT
from .sign_in import ALLOW_PATH, AgentSignIn

DEFAULT_PORT = 8790
PER_MINUTE = 120
SIGN_IN_PER_MINUTE = 30  # the sign-in pages are open to anyone who has the address
ALL_SENDERS = 10  # a cap on everyone together: the sender's address comes from a header a sender can fake
SIGN_IN = "(sign-in)"  # the name these requests are counted and logged under
OPEN_PATHS = ("/.well-known/", "/authorize", "/token", "/register", "/revoke", ALLOW_PATH)
AUDIT_FILE = "agent-audit.log"
METADATA_PATH = "/.well-known/oauth-authorization-server"

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
App = Callable[[Scope, Receive, Send], Awaitable[None]]


class Gate:
    """ASGI middleware in front of the MCP app: agent key, rate limit and audit line, in that order."""

    def __init__(
        self,
        app: App,
        keys: AgentKeys,
        audit: Path,
        per_minute: int = PER_MINUTE,
        clock: Callable[[], float] = time.monotonic,
        sign_in: AgentSignIn | None = None,
        sign_in_app: App | None = None,
        resource_metadata: str = "",
    ) -> None:
        self.app = app
        self.keys = keys
        self.sign_in = sign_in
        self.sign_in_app = sign_in_app
        self.resource_metadata = resource_metadata
        self.audit = audit
        self.per_minute = per_minute
        self.clock = clock
        self.recent: dict[str, deque[float]] = {}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)  # lifespan events pass through
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        # Through the tunnel every request comes from 127.0.0.1: Cloudflare names the real sender
        sender = headers.get("cf-connecting-ip") or (scope.get("client") or ("?",))[0]
        path = str(scope.get("path", ""))
        if self.sign_in_app is not None and path.startswith(OPEN_PATHS):
            bucket = f"{path == '/token'} {sender}"  # an agent's hourly refresh is never crowded out by pages
            if not self._allowed(f"{path == '/token'} (everyone)", SIGN_IN_PER_MINUTE * ALL_SENDERS):
                await _answer(send, 429, "too many sign-in requests: wait a minute", {"retry-after": "60"})
                return
            await self._pass(self.sign_in_app, SIGN_IN, SIGN_IN_PER_MINUTE, scope, receive, send, bucket)
            return
        auth = headers.get("authorization", "")
        key = auth[7:].strip() if auth[:7].lower() == "bearer " else ""
        name = (self.keys.who(key) or (self.sign_in.agent_of(key) if self.sign_in else None)) if key else None
        if name is None:
            limit = self.per_minute
            if not (self._allowed(f"(no key) {sender}", limit) and self._allowed("(no key)", limit * ALL_SENDERS)):
                await _answer(send, 429, "too many requests without a key: wait a minute", {"retry-after": "60"})
                return  # not logged: a flood of these would only fill the log
            challenge = 'Bearer realm="video-chain", error="invalid_token"'
            if self.resource_metadata:
                challenge += f', resource_metadata="{self.resource_metadata}"'
            await _answer(
                send,
                401,
                "an agent key is needed: make one with `videochain agents add NAME`",
                {"www-authenticate": challenge},
            )
            self._log("-", scope, 401)
            return
        await self._pass(self.app, name, self.per_minute, scope, receive, send)

    async def _pass(
        self, app: App, name: str, limit: int, scope: Scope, receive: Receive, send: Send, bucket: str = ""
    ) -> None:
        """Hand the request on under `name`, within the rate limit of `bucket` (the name's own unless given),
        and log how it ended."""
        if not self._allowed(bucket or name, limit):
            await _answer(send, 429, "too many requests from this agent: wait a minute", {"retry-after": "60"})
            self._log(name, scope, 429)
            return
        status = 500

        async def watched(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = int(message["status"])
            await send(message)

        known = AGENT.set(name)  # the tools read it: an approval card only for an agent the person trusts
        try:
            await app(scope, receive, watched)
        finally:
            AGENT.reset(known)
            self._log(name, scope, status)

    def _allowed(self, name: str, limit: int) -> bool:
        now = self.clock()
        if len(self.recent) > 1000:  # forget senders that went quiet, so many addresses cannot fill memory
            self.recent = {k: w for k, w in self.recent.items() if w and w[-1] > now - 60}
        window = self.recent.setdefault(name, deque())
        while window and window[0] <= now - 60:
            window.popleft()
        if len(window) >= limit:
            return False
        window.append(now)
        return True

    def _log(self, name: str, scope: Scope, status: int) -> None:
        when = datetime.now(UTC).isoformat(timespec="seconds")
        headers = dict(scope.get("headers", []))
        version = re.sub(r"[^0-9-]", "", headers.get(b"mcp-protocol-version", b"").decode("latin-1"))[:10]
        said = f" protocol={version}" if version else ""  # which MCP revision the agent's app speaks
        line = f"{when} agent={name!r} {scope.get('method', '?')} {scope.get('path', '?')} {status}{said}\n"
        self.audit.parent.mkdir(parents=True, exist_ok=True)
        with self.audit.open("a", encoding="utf-8") as file:
            file.write(line)


async def _answer(send: Send, status: int, message: str, extra: dict[str, str]) -> None:
    body = json.dumps({"error": message}).encode("utf-8")
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
    headers += [(k.encode("latin-1"), v.encode("latin-1")) for k, v in extra.items()]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


def allowed_hosts(port: int, public_host: str | None) -> list[str]:
    hosts = [f"127.0.0.1:{port}", f"localhost:{port}"]
    if public_host:
        hosts.append(public_host.removeprefix("https://").removeprefix("http://").rstrip("/"))
    return hosts


def http_app(home: Path, port: int, public_host: str | None) -> Gate:
    """The gated ASGI app: stateless Streamable HTTP with plain JSON answers, which every agent and every
    tunnel handles, on both protocol eras."""
    from mcp.server.transport_security import TransportSecuritySettings

    from .server import build

    hosts = allowed_hosts(port, public_host)
    mcp_app = build(home, remote=True).streamable_http_app(
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(allowed_hosts=hosts),
    )
    issuer = f"https://{hosts[-1]}" if public_host else f"http://127.0.0.1:{port}"
    sign_in = AgentSignIn(home, issuer)
    return Gate(
        mcp_app,
        AgentKeys(home),
        home / AUDIT_FILE,
        sign_in=sign_in,
        sign_in_app=_sign_in_app(sign_in, issuer, hosts),
        resource_metadata=f"{issuer}/.well-known/oauth-protected-resource/mcp",
    )


def _sign_in_app(sign_in: AgentSignIn, issuer: str, hosts: list[str]) -> App:
    """The OAuth routes MCP clients expect (metadata, registration, authorize, token, revoke) and the allow
    page, answering only on the same host names as the MCP app."""
    from mcp.server.auth.handlers.metadata import MetadataHandler
    from mcp.server.auth.routes import (
        build_metadata,
        cors_middleware,
        create_auth_routes,
        create_protected_resource_routes,
    )
    from mcp.server.auth.settings import ClientRegistrationOptions, RevocationOptions
    from pydantic import AnyHttpUrl
    from starlette.applications import Starlette
    from starlette.middleware import Middleware
    from starlette.middleware.trustedhost import TrustedHostMiddleware
    from starlette.routing import Route

    url = AnyHttpUrl(issuer)
    registration, revocation = ClientRegistrationOptions(enabled=True), RevocationOptions(enabled=True)
    routes = create_auth_routes(sign_in, url, client_registration_options=registration, revocation_options=revocation)
    # The library's metadata, plus what it leaves out: every answer to a sign-in names its issuer, and an agent
    # may name itself by the address of its own document, with no secret, instead of registering
    metadata = build_metadata(url, None, registration, revocation)
    metadata.authorization_response_iss_parameter_supported = True
    metadata.client_id_metadata_document_supported = True
    metadata.token_endpoint_auth_methods_supported = ["none", "client_secret_post", "client_secret_basic"]
    told = cors_middleware(MetadataHandler(metadata).handle, ["GET", "OPTIONS"])
    routes = [
        Route(METADATA_PATH, told, methods=["GET", "OPTIONS"]) if getattr(r, "path", "") == METADATA_PATH else r
        for r in routes
    ]
    for resource in (f"{issuer}/mcp", issuer):  # some agents ask without the /mcp path
        routes += create_protected_resource_routes(AnyHttpUrl(resource), [url], resource_name="video-chain")
    routes.append(Route(ALLOW_PATH, sign_in.allow, methods=["GET", "POST"]))
    names = [h.rsplit(":", 1)[0] if h.startswith(("127.", "localhost")) else h for h in hosts]
    return NamesIssuer(
        Starlette(routes=routes, middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=names)]),
        issuer,
        str(url),  # the issuer exactly as the metadata states it, trailing slash and all: agents compare the text
    )


class NamesIssuer:
    """Every answer to a sign-in that goes back to the agent names the issuer (`iss`, RFC 9207), errors from
    the library included, since the metadata says so. An agent that signs in to several places then knows a
    code or an error is really from here. Redirects within video-chain (to the allow page) are left alone."""

    def __init__(self, app: App, issuer: str, named: str) -> None:
        self.app, self.issuer, self.named = app, issuer, named

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def naming(message: Message) -> None:
            if message["type"] == "http.response.start" and 300 <= int(message["status"]) < 400:
                message["headers"] = [
                    (name, self._named(value) if name.lower() == b"location" else value)
                    for name, value in message.get("headers", [])
                ]
            await send(message)

        await self.app(scope, receive, naming)

    def _named(self, location: bytes) -> bytes:
        """The way back with `iss` set to this issuer: one already there (from the agent's own address) is
        replaced, and every other parameter is kept as it was, empty ones included."""
        where = location.decode("latin-1")
        if where.startswith(f"{self.issuer}/"):
            return location
        parts = urlsplit(where)
        query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "iss"]
        return urlunsplit(parts._replace(query=urlencode([*query, ("iss", self.named)]))).encode("latin-1")


def serve(home: Path, port: int, public_host: str | None) -> None:
    import uvicorn

    uvicorn.run(http_app(home, port, public_host), host="127.0.0.1", port=port, log_level="warning")
