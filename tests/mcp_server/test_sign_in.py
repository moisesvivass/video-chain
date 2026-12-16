"""Signing a cloud agent in with OAuth: an agent whose connector takes only an address (Claude Duet, Meta Muse)
registers, the person allows it on video-chain's own page with the agent key they made, and the agent then
uses the tools under that agent's name. A wrong key gets nowhere, and revoking the key ends the sign-in."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urljoin, urlparse

import httpx
import httpx2
import pytest
from mcp import Client
from mcp.client.auth import OAuthClientProvider, TokenStorage
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import AuthorizationCodeResult, OAuthClientInformationFull, OAuthClientMetadata, OAuthToken

from tests.mcp_server.test_http import serving
from videochain.auth.agent_keys import AgentKeys
from videochain.mcp.http import AUDIT_FILE
from videochain.mcp.sign_in import SIGN_INS_FILE

REDIRECT = "https://claude.ai/api/mcp/auth_callback"


class Memory(TokenStorage):
    def __init__(self) -> None:
        self.tokens: OAuthToken | None = None
        self.client: OAuthClientInformationFull | None = None

    async def get_tokens(self) -> OAuthToken | None:
        return self.tokens

    async def set_tokens(self, tokens: OAuthToken) -> None:
        self.tokens = tokens

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        return self.client

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        self.client = client_info


class Person:
    """Opens the allow page the agent sends them to and answers it, as a person in a browser would."""

    def __init__(self, keys: list[str], decision: str = "allow") -> None:
        self.keys, self.decision = keys, decision
        self.pages: list[str] = []
        self.policy = ""
        self.back: dict[str, list[str]] = {}

    async def open(self, authorize_url: str) -> None:
        async with httpx.AsyncClient() as browser:
            allow = (await browser.get(authorize_url)).headers["location"]
            page = await browser.get(allow)
            self.pages.append(page.text)
            self.policy = page.headers.get("content-security-policy", "")
            ask = re.search(r'name=request value="([^"]+)"', page.text)
            assert ask is not None
            for key in self.keys:
                answer = await browser.post(
                    urljoin(allow, "/allow"), data={"request": ask.group(1), "key": key, "decision": self.decision}
                )
                if answer.status_code == 303:
                    self.back = parse_qs(urlparse(answer.headers["location"]).query)
                    return
                self.pages.append(answer.text)

    async def code(self) -> AuthorizationCodeResult:
        if "code" not in self.back:
            raise RuntimeError(f"no code: {self.back}")
        # with the issuer it named: the client checks it against the metadata before it uses the code
        return AuthorizationCodeResult(
            code=self.back["code"][0], state=self.back.get("state", [None])[0], iss=self.back.get("iss", [None])[0]
        )


def signed_in(
    url: str, person: Person, storage: Memory, *calls: tuple[str, dict[str, Any]], back: str = REDIRECT
) -> list[str]:
    auth = OAuthClientProvider(
        url,
        OAuthClientMetadata(client_name="Claude Duet", redirect_uris=[back]),  # type: ignore[list-item]
        storage,
        redirect_handler=person.open,
        callback_handler=person.code,
    )

    async def go() -> list[str]:
        async with (
            httpx2.AsyncClient(auth=auth, timeout=30) as http,
            Client(streamable_http_client(url, http_client=http)) as client,
        ):
            return [json.dumps((await client.call_tool(n, a)).model_dump(mode="json")) for n, a in calls]

    return asyncio.run(go())


def test_an_agent_signs_in_with_its_key_and_uses_the_tools(home: Path) -> None:
    with serving(home) as (url, key):
        person, storage = Person(["vck_wrong", key]), Memory()
        (setup,) = signed_in(url, person, storage, ("setup", {}))
    assert "video-chain set up" in setup
    first, wrong = person.pages
    assert "Let Claude Duet use video-chain?" in first and "It signs in from <strong>claude.ai</strong>" in first
    assert "form-action 'self' https://claude.ai;" in person.policy  # or the browser stops at the way back
    assert "That is not one of your agent keys. 4 tries left." in wrong
    assert storage.tokens is not None and storage.tokens.access_token.startswith("vca_")
    stored = (home / SIGN_INS_FILE).read_text(encoding="utf-8")
    assert storage.tokens.access_token not in stored and key not in stored  # only hashes are kept
    log = (home / AUDIT_FILE).read_text(encoding="utf-8")
    assert "agent='Duet' POST /mcp 200" in log and key not in log and "vca_" not in log


def test_revoking_the_key_ends_the_sign_in(home: Path) -> None:
    with serving(home) as (url, key):
        storage = Memory()
        signed_in(url, Person([key]), storage, ("setup", {}))
        assert storage.tokens is not None
        AgentKeys(home).revoke("Duet")
        answer = httpx.post(url, headers={"Authorization": f"Bearer {storage.tokens.access_token}"}, json={})
    assert answer.status_code == 401
    assert 'resource_metadata="http://127.0.0.1:' in answer.headers["www-authenticate"]


def test_cancel_or_too_many_wrong_keys_give_no_code(home: Path) -> None:
    with serving(home) as (url, _):
        refused = Person(["whatever"], decision="cancel")
        with pytest.raises(Exception):  # noqa: B017 - the client stops: no code came back
            signed_in(url, refused, Memory(), ("setup", {}))
        guessing = Person([f"vck_guess{i}" for i in range(6)])
        with pytest.raises(Exception):  # noqa: B017
            signed_in(url, guessing, Memory(), ("setup", {}))
    assert refused.back["error"] == ["access_denied"]
    assert "Too many wrong keys" in guessing.pages[-2] and "Sign-in ended" in guessing.pages[-1]  # the 6th


def test_the_allow_page_runs_no_script_and_cannot_be_framed(home: Path) -> None:
    with serving(home) as (url, _):
        base = url.removesuffix("/mcp")
        meta = httpx.get(f"{base}/.well-known/oauth-protected-resource/mcp").json()
        assert meta["resource"] == url and meta["authorization_servers"] == [f"{base}/"]
        gone = httpx.get(f"{base}/allow?request=nothing")
    assert gone.status_code == 410
    policy = gone.headers["content-security-policy"]
    assert "default-src 'none'" in policy and "frame-ancestors 'none'" in policy and "script" not in policy


def test_an_answer_from_another_site_is_not_taken(home: Path) -> None:
    with serving(home) as (url, key):
        base = url.removesuffix("/mcp")
        forged = httpx.post(
            f"{base}/allow", data={"request": "x", "key": key}, headers={"Origin": "https://evil.example"}
        )
    assert forged.status_code == 403 and "another site" in forged.text


def test_a_key_signs_in_only_from_the_site_it_first_came_from(home: Path) -> None:
    """A stranger who registers their own client and lures the person to its allow page gets nothing."""
    with serving(home) as (url, key):
        signed_in(url, Person([key]), Memory(), ("setup", {}))
        lured = Person([key])
        with pytest.raises(Exception):  # noqa: B017 - no code: the key is tied to claude.ai
            signed_in(url, lured, Memory(), ("setup", {}), back="https://evil.example/cb")
    assert "signs Duet in from https://claude.ai" in lured.pages[-1] and "so it was not taken" in lured.pages[-1]


def test_a_registration_returns_only_to_https_and_stays_small(home: Path) -> None:
    with serving(home) as (url, _):
        register = url.removesuffix("/mcp") + "/register"
        plain = httpx.post(register, json={"redirect_uris": ["http://evil.example/cb"]})
        big = httpx.post(register, json={"redirect_uris": [REDIRECT], "client_name": "x" * 20_000})
        local = httpx.post(register, json={"redirect_uris": ["http://127.0.0.1:5000/cb"]})
    assert plain.status_code == 400 and plain.json()["error"] == "invalid_redirect_uri"
    assert big.status_code == 400 and local.status_code == 201


def test_a_refresh_token_used_twice_ends_the_whole_sign_in(home: Path) -> None:
    with serving(home) as (url, key):
        storage = Memory()
        signed_in(url, Person([key]), storage, ("setup", {}))
        assert storage.tokens is not None and storage.client is not None
        token = url.removesuffix("/mcp") + "/token"
        client = {"client_id": storage.client.client_id, "client_secret": storage.client.client_secret or ""}

        def refresh(with_token: str | None) -> httpx.Response:
            return httpx.post(token, data={"grant_type": "refresh_token", "refresh_token": with_token, **client})

        first = refresh(storage.tokens.refresh_token)
        copy = refresh(storage.tokens.refresh_token)  # a second holder of the same token
        after = refresh(first.json()["refresh_token"])
    assert first.status_code == 200 and copy.status_code == 400 and after.status_code == 400


def test_every_answer_to_a_sign_in_names_its_issuer(home: Path) -> None:
    """RFC 9207, which MCP asks for since 2026-07-28: the code, a refusal and the library's own errors all say
    who sent them, written exactly as the metadata writes the issuer, and the metadata says they do."""
    with serving(home) as (url, key):
        base = url.removesuffix("/mcp")
        metadata = httpx.get(f"{base}/.well-known/oauth-authorization-server").json()
        allowed, refused = Person([key]), Person(["whatever"], decision="cancel")
        signed_in(url, allowed, Memory(), ("setup", {}))
        with pytest.raises(Exception):  # noqa: B017 - no code came back
            signed_in(url, refused, Memory(), ("setup", {}))
        client = httpx.post(f"{base}/register", json={"redirect_uris": [REDIRECT], "client_name": "Duet"}).json()
        wrong = httpx.get(
            f"{base}/authorize",
            params={
                "client_id": client["client_id"],
                "redirect_uri": REDIRECT,
                "response_type": "token",  # not offered: the library answers with an error, sent back to the agent
                "code_challenge": "x" * 43,
                "code_challenge_method": "S256",
                "state": "s",
            },
        )
    assert metadata["authorization_response_iss_parameter_supported"] is True
    issuer = metadata["issuer"]
    assert allowed.back["iss"] == [issuer] and "code" in allowed.back
    assert refused.back["iss"] == [issuer] and refused.back["error"] == ["access_denied"]
    assert wrong.status_code in (302, 303)
    sent_back = parse_qs(urlparse(wrong.headers["location"]).query)
    assert sent_back["iss"] == [issuer] and "error" in sent_back
