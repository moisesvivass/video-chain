"""Agents that name themselves by an address: OAuth Client ID Metadata Documents, the way MCP asks agents to
register since 2026-07-28 (open registration is deprecated).

The agent's `client_id` is an https address, and the document there says its name and where to send the person
back. video-chain fetches it when the agent starts a sign-in. Since the address comes from whoever starts the
sign-in, the fetch is the risky part, and it is guarded so it can reach only a public web server:

- https on the standard port, a host name (not a bare address), no user name or password, no fragment.
- Every address the name resolves to must be public: nothing on this computer, the home network, link-local
  (cloud metadata) or reserved. The request then goes to the address that was checked, with the host name for
  the certificate, so a name that changes its answer in between cannot redirect it.
- No redirects, a short timeout and a small size cap.
- The document must name itself by exactly that address, give a name and https return addresses, and ask for
  no client secret (video-chain keeps none for these agents).

Documents are cached for as long as their server says, within limits, so a sign-in does not fetch twice.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import socket
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx
from mcp.shared.auth import OAuthClientInformationFull
from pydantic import ValidationError

MAX_SIZE = 5 * 1024  # bytes: the draft says documents should stay small
TIMEOUT = 5.0  # seconds, for the whole lookup and fetch together
FAILED_FOR = 60  # seconds a failed address is not tried again
PER_MINUTE = 20  # fetches of documents, new or again, for everyone together: each one goes out from this computer
FRESH_DEFAULT = 10 * 60  # seconds a document is kept when its server says nothing
FRESH_MAX = 24 * 60 * 60
MAX_CACHED = 50
MAX_RETURNS = 5

Resolve = Callable[[str], Awaitable[list[str]]]
Fetch = Callable[[str, str, str], Awaitable[tuple[int, dict[str, str], bytes]]]


class ClientDocumentError(ValueError):
    """Why an agent's address could not be used, in words for the person or the agent's developer."""


class SiteDown(ClientDocumentError):
    """The agent's site could not be reached or had trouble: unlike a refusal, it says nothing about the agent."""


def is_document_address(client_id: str) -> bool:
    """Whether a client_id is an address to fetch rather than one video-chain gave out at registration."""
    return client_id.startswith("https://")


def checked_address(client_id: str) -> tuple[str, str]:
    """The host and path of an address that may be fetched, or a refusal."""
    if len(client_id) > 2048:
        raise ClientDocumentError("the agent's address is too long")
    parts = urlsplit(client_id)
    if parts.scheme != "https" or not parts.hostname:
        raise ClientDocumentError("the agent's address must start with https://")
    if parts.username is not None or parts.password is not None or parts.fragment or "@" in parts.netloc:
        raise ClientDocumentError("the agent's address may not hold a user name, a password or a #part")
    if parts.port not in (None, 443):
        raise ClientDocumentError("the agent's address must use the standard https port")
    if parts.path in ("", "/") or "/./" in f"{parts.path}/" or "/../" in f"{parts.path}/":
        raise ClientDocumentError("the agent's address must name a document, like https://site/client.json")
    host = parts.hostname
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ClientDocumentError("the agent's address must use a site's name, not a bare IP address")
    if "." not in host or host.endswith((".local", ".internal", ".localhost", ".lan", ".home.arpa")):
        raise ClientDocumentError("the agent's address must be a public site")
    target = parts.path + (f"?{parts.query}" if parts.query else "")
    return host, target


# IPv6 ranges that carry or translate an IPv4 address, or are deprecated site-local, which Python may still
# call global: refused outright rather than reasoned about
_TUNNELS = tuple(ipaddress.ip_network(n) for n in ("::/96", "64:ff9b::/96", "64:ff9b:1::/48", "2002::/16", "fec0::/10"))


def public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        elif any(ip in net for net in _TUNNELS):
            return False
    return ip.is_global and not ip.is_multicast


async def resolve_host(host: str) -> list[str]:
    """Every address the name resolves to, for https, in the system's order of preference."""
    found = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(info[4][0]) for info in found))


async def fetch_pinned(address: str, host: str, target: str) -> tuple[int, dict[str, str], bytes]:
    """GET https://host/target from `address`, the one that was checked, with the host name for the
    certificate and the Host header. No redirects, at most MAX_SIZE bytes."""
    where = f"[{address}]" if ":" in address else address
    async with (
        httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False, trust_env=False) as http,
        http.stream(
            "GET",
            f"https://{where}{target}",
            headers={"Host": host, "Accept": "application/json"},
            extensions={"sni_hostname": host},
        ) as answer,
    ):
        body = b""
        async for chunk in answer.aiter_bytes():
            body += chunk
            if len(body) > MAX_SIZE:
                raise ClientDocumentError("the agent's document is too large")
        return answer.status_code, {k.lower(): v for k, v in answer.headers.items()}, body


@dataclass
class _Cached:
    client: OAuthClientInformationFull
    until: float


@dataclass
class ClientDocuments:
    """Fetches, checks and caches agents' documents. `resolve` and `fetch` are the network, swapped in tests."""

    safe_return: Callable[[str], bool]
    resolve: Resolve | None = None  # None: the real network, `resolve_host` and `fetch_pinned`
    fetch: Fetch | None = None
    clock: Callable[[], float] = time.time
    cache: dict[str, _Cached] = field(default_factory=dict)
    failed: dict[str, float] = field(default_factory=dict)  # address -> when it may be tried again
    recent: list[float] = field(default_factory=list)  # when the last fetches went out

    async def client(self, client_id: str) -> OAuthClientInformationFull:
        """The agent's checked document. A document fetched before is kept even past its time, and used when
        its site cannot be reached, so a signed-in agent does not lose its sign-in because its site is down."""
        now = self.clock()
        cached = self.cache.get(client_id)
        if cached is not None and cached.until > now:
            return cached.client
        if cached is None and self.failed.get(client_id, 0) > now:
            raise ClientDocumentError("this address failed a moment ago: try again in a minute")
        self.recent = [t for t in self.recent if t > now - 60]
        if len(self.recent) >= PER_MINUTE:  # a document its site says never to keep counts each time too
            if cached is not None:
                return cached.client
            raise ClientDocumentError("too many new agents are signing in: try again in a minute")
        self.recent.append(now)
        try:
            async with asyncio.timeout(TIMEOUT):
                client, fresh = await self._fetched(client_id)
        except (ClientDocumentError, TimeoutError) as err:
            if cached is not None and isinstance(err, SiteDown | TimeoutError):
                return cached.client  # the last good one, while its site is down
            self.cache.pop(client_id, None)  # its site said no: what it said before no longer counts
            self._forget_failed(now)
            self.failed[client_id] = now + FAILED_FOR
            if isinstance(err, ClientDocumentError):
                raise
            raise ClientDocumentError("the agent's site took too long to answer") from None
        self._keep(client_id, _Cached(client, self.clock() + fresh))
        return client

    async def _fetched(self, client_id: str) -> tuple[OAuthClientInformationFull, float]:
        host, target = checked_address(client_id)
        try:
            addresses = await (self.resolve or resolve_host)(host)
        except (OSError, ValueError):  # ValueError: a name that cannot be written in IDNA
            raise SiteDown(f"{host} could not be found") from None
        if not addresses or not all(map(public, addresses)):
            raise ClientDocumentError(f"{host} is not a public site, so video-chain does not fetch from it")
        for address in addresses:  # in order: an IPv6 address may be unreachable from a home network
            try:
                status, headers, body = await (self.fetch or fetch_pinned)(address, host, target)
                break
            except (httpx.HTTPError, httpx.InvalidURL):
                continue
        else:
            raise SiteDown(f"{host} did not answer")
        if status >= 500:
            raise SiteDown(f"{host} had trouble ({status}) giving the agent's document")
        if status != 200:
            raise ClientDocumentError(f"{host} answered {status} for the agent's document")
        return self._checked(client_id, headers, body), _fresh_for(headers)

    def _keep(self, client_id: str, entry: _Cached) -> None:
        self.cache.pop(client_id, None)
        while len(self.cache) >= MAX_CACHED:
            del self.cache[next(iter(self.cache))]  # the oldest first: dicts keep order
        self.cache[client_id] = entry

    def _forget_failed(self, now: float) -> None:
        if len(self.failed) >= MAX_CACHED:
            self.failed = {k: t for k, t in self.failed.items() if t > now}

    def _checked(self, client_id: str, headers: dict[str, str], body: bytes) -> OAuthClientInformationFull:
        if "json" not in headers.get("content-type", ""):
            raise ClientDocumentError("the agent's document is not JSON")
        try:
            data: Any = json.loads(body)
        except ValueError:
            raise ClientDocumentError("the agent's document is not valid JSON") from None
        if not isinstance(data, dict):
            raise ClientDocumentError("the agent's document is not a JSON object")
        if data.get("client_id") != client_id:
            raise ClientDocumentError("the agent's document names another address than its own")
        name, returns = data.get("client_name"), data.get("redirect_uris")
        if not isinstance(name, str) or not name.strip():
            raise ClientDocumentError("the agent's document gives no name")
        if not isinstance(returns, list) or not 1 <= len(returns) <= MAX_RETURNS:
            raise ClientDocumentError(f"the agent's document must give 1 to {MAX_RETURNS} return addresses")
        if not all(isinstance(uri, str) for uri in returns):
            raise ClientDocumentError("the agent's return addresses must be https")
        if data.get("token_endpoint_auth_method", "none") != "none" or "client_secret" in data:
            raise ClientDocumentError("video-chain signs these agents in without a client secret")
        try:
            client = OAuthClientInformationFull(
                client_id=client_id,
                client_name=name.strip()[:100],
                redirect_uris=returns,
                token_endpoint_auth_method="none",  # noqa: S106 (a method name, not a secret)
                grant_types=["authorization_code", "refresh_token"],
                response_types=["code"],
            )
        except ValidationError:
            raise ClientDocumentError("the agent's document is not one video-chain can read") from None
        # checked as the library will use them, normalized, the way a registration is checked
        if not all(self.safe_return(str(uri)) for uri in client.redirect_uris or []):
            raise ClientDocumentError("the agent's return addresses must be https")
        return client


def _fresh_for(headers: dict[str, str]) -> float:
    """Seconds to keep a document: its Cache-Control max-age within limits, nothing when told not to store."""
    control = [part.strip().lower() for part in headers.get("cache-control", "").split(",")]
    if "no-store" in control or "no-cache" in control:
        return 0
    for part in control:
        if part.startswith("max-age="):
            try:
                return float(min(max(int(part[8:]), 0), FRESH_MAX))
            except ValueError:
                break
    return FRESH_DEFAULT
