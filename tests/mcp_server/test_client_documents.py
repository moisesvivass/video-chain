"""Agents that name themselves by the address of their own document (Client ID Metadata Documents, MCP
2026-07-28): the fetch reaches only a public site, the document must name itself and return only to https, and
the whole sign-in works with the MCP library's own client."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import httpx2
import pytest
from mcp import Client
from mcp.client.auth import OAuthClientProvider
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import OAuthClientMetadata

from tests.mcp_server.test_http import serving
from tests.mcp_server.test_sign_in import REDIRECT, Memory, Person
from videochain.mcp import client_documents
from videochain.mcp.client_documents import ClientDocumentError, ClientDocuments, checked_address, public
from videochain.mcp.sign_in import _safe_return

ADDRESS = "https://agent.example/oauth/client.json"


def document(**changes: Any) -> dict[str, Any]:
    return {"client_id": ADDRESS, "client_name": "Duet", "redirect_uris": [REDIRECT], **changes}


class Network:
    """A stand-in internet: what each name resolves to, and the one document served."""

    def __init__(self, body: Any, addresses: list[str] | None = None, headers: dict[str, str] | None = None) -> None:
        self.body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.addresses = ["93.184.215.14"] if addresses is None else addresses
        self.headers = {"content-type": "application/json", **(headers or {})}
        self.fetched: list[tuple[str, str, str]] = []

    async def resolve(self, host: str) -> list[str]:
        return self.addresses

    async def fetch(self, address: str, host: str, target: str) -> tuple[int, dict[str, str], bytes]:
        self.fetched.append((address, host, target))
        return 200, self.headers, self.body


def fetched(network: Network, client_id: str = ADDRESS, clock: float = 0.0) -> Any:
    documents = ClientDocuments(_safe_return, network.resolve, network.fetch, clock=lambda: clock)
    return asyncio.run(documents.client(client_id))


@pytest.mark.parametrize(
    "address",
    [
        "http://agent.example/client.json",
        "https://agent.example",
        "https://agent.example/",
        "https://user@agent.example/client.json",
        "https://agent.example:8443/client.json",
        "https://agent.example/client.json#x",
        "https://93.184.215.14/client.json",
        "https://[::1]/client.json",
        "https://localhost/client.json",
        "https://printer.local/client.json",
        "https://agent.example/a/../client.json",
    ],
)
def test_only_a_named_public_https_document_is_fetched(address: str) -> None:
    with pytest.raises(ClientDocumentError):
        checked_address(address)


def test_a_good_address_is_split_into_host_and_path() -> None:
    assert checked_address("https://agent.example/o/c.json?v=1") == ("agent.example", "/o/c.json?v=1")


@pytest.mark.parametrize(
    "where",
    ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "100.64.0.1", "::1", "fe80::1", "::ffff:10.0.0.1"],
)
def test_a_name_that_points_inside_is_refused_before_any_fetch(where: str) -> None:
    assert not public(where)
    network = Network(document(), addresses=["93.184.215.14", where])  # one inside address is enough
    with pytest.raises(ClientDocumentError, match="not a public site"):
        fetched(network)
    assert network.fetched == []


def test_the_fetch_goes_to_the_address_that_was_checked() -> None:
    network = Network(document())
    client = fetched(network)
    assert network.fetched == [("93.184.215.14", "agent.example", "/oauth/client.json")]
    assert client.client_id == ADDRESS and client.client_name == "Duet"
    assert client.token_endpoint_auth_method == "none" and client.client_secret is None


@pytest.mark.parametrize(
    ("body", "why"),
    [
        (document(client_id="https://other.example/client.json"), "another address"),
        (document(client_name=""), "no name"),
        (document(redirect_uris=[]), "return addresses"),
        (document(redirect_uris=["http://evil.example/cb"]), "must be https"),
        (document(redirect_uris=["http://evil.example\\@localhost/cb"]), "must be https"),  # localhost only to urlparse
        (document(token_endpoint_auth_method="client_secret_basic"), "without a client secret"),
        (document(client_secret="SENTINEL-not-a-secret"), "without a client secret"),
        (b"not json", "not valid JSON"),
        ([1, 2], "not a JSON object"),
    ],
)
def test_a_document_that_does_not_hold_up_is_refused(body: Any, why: str) -> None:
    with pytest.raises(ClientDocumentError, match=why):
        fetched(Network(body))


def test_a_document_is_kept_as_long_as_its_server_says() -> None:
    network = Network(document(), headers={"cache-control": "public, max-age=60"})
    documents = ClientDocuments(_safe_return, network.resolve, network.fetch, clock=lambda: now)
    now = 0.0
    asyncio.run(documents.client(ADDRESS))
    now = 30.0
    asyncio.run(documents.client(ADDRESS))
    assert len(network.fetched) == 1
    now = 61.0
    asyncio.run(documents.client(ADDRESS))
    assert len(network.fetched) == 2


def test_a_document_marked_no_store_is_fetched_each_time() -> None:
    network = Network(document(), headers={"cache-control": "no-store"})
    documents = ClientDocuments(_safe_return, network.resolve, network.fetch, clock=lambda: 0.0)
    asyncio.run(documents.client(ADDRESS))
    asyncio.run(documents.client(ADDRESS))
    assert len(network.fetched) == 2


def test_a_no_store_document_still_counts_against_the_fetches_a_minute() -> None:
    """Fetched again on every sign-in step, but never past the cap: the last good one answers meanwhile."""
    network = Network(document(), headers={"cache-control": "no-store"})
    documents = ClientDocuments(_safe_return, network.resolve, network.fetch, clock=lambda: 0.0)
    for _ in range(client_documents.PER_MINUTE + 5):
        asyncio.run(documents.client(ADDRESS))
    assert len(network.fetched) == client_documents.PER_MINUTE


def test_an_agent_signs_in_by_its_address_with_the_librarys_own_client(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The MCP client sees `client_id_metadata_document_supported`, skips registration, and signs in with its
    address; the allow page names it from its document."""
    network = Network(document())
    monkeypatch.setattr(client_documents, "resolve_host", network.resolve)
    monkeypatch.setattr(client_documents, "fetch_pinned", network.fetch)
    with serving(home) as (url, key):
        base = url.removesuffix("/mcp")
        metadata = httpx.get(f"{base}/.well-known/oauth-authorization-server").json()
        person, storage = Person([key]), Memory()
        auth = OAuthClientProvider(
            url,
            OAuthClientMetadata(client_name="Duet", redirect_uris=[REDIRECT]),  # type: ignore[list-item]
            storage,
            redirect_handler=person.open,
            callback_handler=person.code,
            client_metadata_url=ADDRESS,
        )

        async def go() -> str:
            async with (
                httpx2.AsyncClient(auth=auth, timeout=30) as http,
                Client(streamable_http_client(url, http_client=http)) as client,
            ):
                return json.dumps((await client.call_tool("setup", {})).model_dump(mode="json"))

        answer = asyncio.run(go())
        registered = httpx.get(f"{base}/.well-known/oauth-authorization-server")  # still there for older agents
    assert (
        metadata["client_id_metadata_document_supported"] is True
        and "none" in metadata["token_endpoint_auth_methods_supported"]
    )
    assert "registration_endpoint" in registered.json()
    assert "video-chain set up" in answer
    assert storage.client is not None and storage.client.client_id == ADDRESS
    assert network.fetched and "Let Duet use video-chain?" in person.pages[0]


def documents_on(network: Network, now: list[float]) -> ClientDocuments:
    return ClientDocuments(_safe_return, network.resolve, network.fetch, clock=lambda: now[0])


def test_an_address_that_does_not_connect_is_skipped_for_the_next() -> None:
    """A home network without IPv6: the first address fails, the next one answers."""
    network = Network(document(), addresses=["2606:2800:21f:cb07:6820:80da:af6b:8b2c", "93.184.215.14"])
    answers = network.fetch

    async def no_ipv6(address: str, host: str, target: str) -> tuple[int, dict[str, str], bytes]:
        if ":" in address:
            raise httpx.ConnectError("network unreachable")
        return await answers(address, host, target)

    network.fetch = no_ipv6  # type: ignore[method-assign]
    assert fetched(network).client_id == ADDRESS


def test_a_signed_in_agent_keeps_its_document_while_its_site_is_down_but_not_when_it_says_no() -> None:
    network, now = Network(document(), headers={"cache-control": "max-age=60"}), [0.0]
    documents = documents_on(network, now)
    asyncio.run(documents.client(ADDRESS))
    now[0] = 120.0

    async def down(*_: Any) -> tuple[int, dict[str, str], bytes]:
        return 503, {}, b""

    documents.fetch = down
    assert asyncio.run(documents.client(ADDRESS)).client_id == ADDRESS  # the last good one

    async def gone(*_: Any) -> tuple[int, dict[str, str], bytes]:
        return 404, {}, b""

    documents.fetch = gone
    with pytest.raises(ClientDocumentError, match="404"):
        asyncio.run(documents.client(ADDRESS))
    assert ADDRESS not in documents.cache  # and it is not kept for later


def test_a_slow_site_and_a_bad_name_end_quickly_and_plainly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client_documents, "TIMEOUT", 0.05)
    network = Network(document())

    async def slow(*_: Any) -> tuple[int, dict[str, str], bytes]:
        await asyncio.sleep(5)
        return 200, {}, b""

    network.fetch = slow  # type: ignore[method-assign]
    with pytest.raises(ClientDocumentError, match="too long"):
        fetched(network)

    async def bad_name(_: str) -> list[str]:
        raise UnicodeError("label too long")

    network.resolve = bad_name  # type: ignore[method-assign]
    with pytest.raises(ClientDocumentError, match="could not be found"):
        fetched(network)


def test_failures_wait_a_minute_and_new_fetches_are_limited() -> None:
    network, now = Network(b"", addresses=["10.0.0.1"]), [0.0]
    documents = documents_on(network, now)
    with pytest.raises(ClientDocumentError, match="not a public site"):
        asyncio.run(documents.client(ADDRESS))
    with pytest.raises(ClientDocumentError, match="a moment ago"):
        asyncio.run(documents.client(ADDRESS))
    for i in range(client_documents.PER_MINUTE - 1):
        with pytest.raises(ClientDocumentError, match="not a public site"):
            asyncio.run(documents.client(f"https://agent.example/{i}.json"))
    with pytest.raises(ClientDocumentError, match="too many new agents"):
        asyncio.run(documents.client("https://agent.example/one-more.json"))
    now[0] = 61.0
    with pytest.raises(ClientDocumentError, match="not a public site"):
        asyncio.run(documents.client("https://agent.example/one-more.json"))
