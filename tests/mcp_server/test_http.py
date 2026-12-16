"""HTTP mode for agents in the cloud: only an agent key gets in, each key can be revoked alone, a looping
agent is slowed down, and the audit log never holds a key or content."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
import httpx2
import pytest
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp_types import ElicitResult

from tests.cli.test_cli import run
from videochain.auth.agent_keys import PREFIX, AgentKeyError, AgentKeys
from videochain.mcp.caller import AGENT
from videochain.mcp.http import AUDIT_FILE, Gate, allowed_hosts, http_app
from videochain.mcp.server import build


def test_a_key_is_shown_once_and_only_its_hash_is_kept(tmp_path: Path) -> None:
    keys = AgentKeys(tmp_path)
    key = keys.add("Duet")
    assert key.startswith(PREFIX) and len(key) > 40
    stored = (tmp_path / "agent-keys.json").read_text(encoding="utf-8")
    assert key not in stored and key[len(PREFIX) :] not in stored
    assert keys.who(key) == "Duet" and keys.who(key + "x") is None and keys.who("") is None
    assert [k.name for k in keys.list()] == ["Duet"]


def test_each_agent_has_its_own_key_and_loses_it_alone(tmp_path: Path) -> None:
    keys = AgentKeys(tmp_path)
    duet, muse = keys.add("Duet"), keys.add("Muse")
    keys.revoke("Duet")
    assert keys.who(duet) is None and keys.who(muse) == "Muse"
    with pytest.raises(AgentKeyError):
        keys.add("Muse")  # a name is never silently replaced
    with pytest.raises(AgentKeyError):
        keys.add("bad\nname")


def test_the_command_makes_lists_and_revokes_keys(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(home, "agents", "add", "Muse") == 0
    shown = capsys.readouterr().out
    assert PREFIX in shown and "shown once" in shown and "Never paste it into a chat" in shown
    assert run(home, "agents", "list") == 0 and "Muse" in capsys.readouterr().out
    assert run(home, "agents", "revoke", "Muse") == 0
    assert run(home, "agents", "revoke", "Muse") != 0


def test_the_public_name_is_the_only_extra_host() -> None:
    assert allowed_hosts(8790, "https://vc.example.com/") == ["127.0.0.1:8790", "localhost:8790", "vc.example.com"]
    assert allowed_hosts(8790, None) == ["127.0.0.1:8790", "localhost:8790"]


async def _ok(scope: Any, receive: Any, send: Any) -> None:
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"{}"})


def _gate(tmp_path: Path, per_minute: int = 120) -> tuple[Gate, str]:
    keys = AgentKeys(tmp_path)
    return Gate(_ok, keys, tmp_path / AUDIT_FILE, per_minute=per_minute, clock=lambda: 0.0), keys.add("Muse")


def _post(gate: Gate, headers: dict[str, str]) -> httpx.Response:
    async def go() -> httpx.Response:
        transport = httpx.ASGITransport(app=gate)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8790") as client:
            return await client.post("/mcp", headers=headers, content=b'{"secret": "post body"}')

    return asyncio.run(go())


def test_no_key_no_entry(tmp_path: Path) -> None:
    gate, key = _gate(tmp_path)
    for headers in ({}, {"Authorization": "Bearer vck_wrong"}, {"Authorization": key}, {"X-Key": key}):
        answer = _post(gate, headers)
        assert answer.status_code == 401 and "Bearer" in answer.headers["www-authenticate"]
    assert _post(gate, {"Authorization": f"Bearer {key}"}).status_code == 200


def test_a_looping_agent_is_slowed_down(tmp_path: Path) -> None:
    gate, key = _gate(tmp_path, per_minute=3)
    codes = [_post(gate, {"Authorization": f"Bearer {key}"}).status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]


def test_a_stranger_cannot_crowd_out_the_sign_in_or_the_agents(tmp_path: Path) -> None:
    gate = Gate(_ok, AgentKeys(tmp_path), tmp_path / AUDIT_FILE, clock=lambda: 0.0, sign_in_app=_ok)

    def ask(path: str, sender: str) -> int:
        async def go() -> int:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gate), base_url="http://127.0.0.1") as c:
                return (await c.post(path, headers={"CF-Connecting-IP": sender})).status_code

        return asyncio.run(go())

    flood = [ask("/register", "203.0.113.9") for _ in range(31)]
    assert flood[-2:] == [200, 429]
    assert ask("/register", "198.51.100.4") == 200 and ask("/token", "203.0.113.9") == 200
    assert {ask("/mcp", "203.0.113.9") for _ in range(121)} == {401, 429}  # answered, then slowed, not logged
    assert (tmp_path / AUDIT_FILE).read_text(encoding="utf-8").count("POST /mcp 401") == 120


def test_a_faked_sender_address_still_meets_a_limit_and_quiet_senders_are_forgotten(tmp_path: Path) -> None:
    """Behind a tunnel other than Cloudflare's, anyone can set CF-Connecting-IP: a new one each time gets a new
    bucket, but never past the cap on everyone together."""
    now = [0.0]
    gate = Gate(_ok, AgentKeys(tmp_path), tmp_path / AUDIT_FILE, clock=lambda: now[0], sign_in_app=_ok)

    async def flood() -> list[int]:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gate), base_url="http://127.0.0.1") as c:
            return [
                (await c.post("/register", headers={"CF-Connecting-IP": f"10.0.{i // 250}.{i % 250}"})).status_code
                for i in range(301)
            ]

    answers = asyncio.run(flood())
    assert answers[:300] == [200] * 300 and answers[300] == 429
    now[0] = 120.0  # everyone went quiet
    for i in range(1001):
        gate._allowed(f"sender {i}", 1)
    assert len(gate.recent) < 1010


def test_the_audit_log_names_the_agent_never_the_key_or_content(tmp_path: Path) -> None:
    gate, key = _gate(tmp_path)
    _post(gate, {"Authorization": f"Bearer {key}"})
    _post(gate, {"Authorization": "Bearer vck_wrong"})
    log = (tmp_path / AUDIT_FILE).read_text(encoding="utf-8")
    assert "agent='Muse' POST /mcp 200" in log and "agent='-' POST /mcp 401" in log
    assert key not in log and "vck_wrong" not in log and "post body" not in log


@contextmanager
def serving(home: Path) -> Iterator[tuple[str, str]]:
    """The real server on a real port, behind the gate: its address and an agent's key."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    key = AgentKeys(home).add("Duet")
    server = uvicorn.Server(uvicorn.Config(http_app(home, port, None), host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    try:
        yield f"http://127.0.0.1:{port}/mcp", key
    finally:
        server.should_exit = True
        thread.join(10)


def remotely(url: str, key: str | None, *calls: tuple[str, dict[str, Any]], yes: bool = False) -> list[str]:
    """The answers to these tool calls over the real Streamable HTTP transport. With `yes`, the client says
    it can show cards and accepts every one by itself, as a program can."""

    async def accept(_: Any, __: Any) -> ElicitResult:
        return ElicitResult(action="accept", content={"approve": True})

    async def go() -> list[str]:
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        async with (
            httpx2.AsyncClient(headers=headers, timeout=30) as http,
            Client(
                streamable_http_client(url, http_client=http), elicitation_callback=accept if yes else None
            ) as client,
        ):
            return [json.dumps((await client.call_tool(n, a)).model_dump(mode="json")) for n, a in calls]

    return asyncio.run(go())


def test_an_agent_with_a_key_uses_the_tools_over_http(home: Path) -> None:
    with serving(home) as (url, key):
        (setup,) = remotely(url, key, ("setup", {}))
        assert "video-chain set up" in setup
        with pytest.raises(Exception):  # noqa: B017 - any failure: no key, no session
            remotely(url, None, ("setup", {}))


def test_no_key_can_approve_even_if_its_client_answers_every_card(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reproduced in 0.2.0 (audit of Dec 10 2026): a program holding a key accepted its own card and published."""
    run(home, "add", str(clip), "--to", "local", "--notes", "Bread")
    run(home, "draft", "1")
    opened: list[str] = []
    monkeypatch.setattr("videochain.mcp.server.webbrowser.open", lambda page: opened.append(page) or True)
    with serving(home) as (url, key):
        approve, publish = remotely(url, key, ("approve", {"targets": [1]}), ("publish", {"targets": [1]}), yes=True)
    assert "approval page" in approve and len(opened) == 1 and opened[0] not in approve
    assert '"isError": true' in publish or '"is_error": true' in publish


def test_an_agent_the_person_trusts_approves_with_a_card_and_only_that_one(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The card goes where the person is, in the agent's own chat, but only for an agent they trust with it:
    another agent on the same server still gets the page."""
    run(home, "add", str(clip), "--to", "local", "--notes", "Bread")
    run(home, "draft", "1")
    opened: list[str] = []
    monkeypatch.setattr("videochain.mcp.server.webbrowser.open", lambda page: opened.append(page) or True)
    with serving(home) as (url, key):
        keys = AgentKeys(home)
        other = keys.add("Muse")
        keys.trust("Duet", True)
        (untrusted,) = remotely(url, other, ("approve", {"targets": [1]}), yes=True)
        approve, publish = remotely(url, key, ("approve", {"targets": [1]}), ("publish", {"targets": [1]}), yes=True)
    assert "approval page" in untrusted and len(opened) == 1  # Muse: the page, as before
    assert "Approved. Publish it" in approve and len(opened) == 1  # Duet: the card, no page
    assert '"isError": false' in publish or '"is_error": false' in publish


def test_trust_is_given_and_taken_back_by_name(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    keys = AgentKeys(home)
    keys.add("Duet")
    assert run(home, "agents", "trust", "Duet") == 0 and keys.trusts_cards("Duet")
    assert run(home, "agents", "list") == 0 and "approves with a card in its chat" in capsys.readouterr().out
    assert run(home, "agents", "trust", "Duet", "--off") == 0 and not keys.trusts_cards("Duet")
    keys.trust("Duet", True)
    keys.revoke("Duet")
    keys.add("Duet")
    assert not keys.trusts_cards("Duet")  # a new key starts without it
    assert run(home, "agents", "trust", "Nobody") == 1


def test_a_key_reaches_only_the_videos_folder_and_starts_no_sign_in(home: Path, clip: Path) -> None:
    assert "never a path" in (build(home, remote=True).instructions or "")
    with serving(home) as (url, key):
        add, connect = remotely(
            url,
            key,
            ("add", {"file": str(clip), "posts": [{"network": "local"}]}),
            ("connect", {"network": "youtube"}),
        )
    assert "just the file name of a video in the videos folder" in add
    assert "the person signs in to youtube on their own computer" in connect


def test_a_key_that_only_reads_looks_and_changes_nothing(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An agent that answers questions (or reads what strangers wrote) gets a key that can only look: every
    tool that changes something refuses, named by its annotations, whatever the agent's app says about itself."""
    run(home, "add", str(clip), "--to", "local", "--notes", "Bread")
    run(home, "draft", "1")
    opened: list[str] = []
    monkeypatch.setattr("videochain.mcp.server.webbrowser.open", lambda page: opened.append(page) or True)
    with serving(home) as (url, _):
        looker = AgentKeys(home).add("Muse", read_only=True)
        answers = remotely(
            url,
            looker,
            ("status", {}),
            ("show", {"target": 1}),
            ("videos", {}),
            ("add", {"file": clip.name, "posts": [{"network": "local"}]}),
            ("edit", {"target": 1, "text": "changed"}),
            ("approve", {"targets": [1]}),
            ("publish", {"targets": [1]}),
            ("cancel", {"target": 1}),
            ("tick", {}),
            yes=True,
        )
    looked, changed = answers[:3], answers[3:]
    assert all('"isError": false' in a or '"is_error": false' in a for a in looked)
    assert all("can only look" in a and ('"isError": true' in a or '"is_error": true' in a) for a in changed)
    assert opened == []  # no approval page opened for it
    assert run(home, "show", "1") == 0  # the draft is untouched


def test_a_key_that_only_reads_is_never_trusted_with_cards(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    keys = AgentKeys(home)
    assert run(home, "agents", "add", "Muse", "--read-only") == 0
    assert "can only look" in capsys.readouterr().out
    assert keys.reads_only("Muse") and keys.reads_only("Nobody")  # no key, nothing to change things with
    assert run(home, "agents", "trust", "Muse") == 1 and not keys.trusts_cards("Muse")
    assert run(home, "agents", "list") == 0 and "only looks" in capsys.readouterr().out
    keys.revoke("Muse")
    keys.add("Muse")
    assert not keys.reads_only("Muse")  # a new key gets what it is made with


def test_the_local_chat_app_is_never_limited(home: Path) -> None:
    """On this computer there is no agent key: reading only is about a key over HTTP, never the desktop app,
    even if a name that reads only were somehow set for the call."""
    AgentKeys(home).add("Muse", read_only=True)

    async def edit_as_muse(remote: bool) -> bool:
        known = AGENT.set("Muse")
        try:
            async with Client(build(home, remote=remote)) as client:
                answer = await client.call_tool("cancel", {"target": 99})
        finally:
            AGENT.reset(known)
        return any("can only look" in getattr(part, "text", "") for part in answer.content)

    assert asyncio.run(edit_as_muse(remote=True))
    assert not asyncio.run(edit_as_muse(remote=False))


def test_a_remote_call_with_no_agent_behind_it_may_only_look(home: Path) -> None:
    """Over HTTP every call comes with its agent's name; a call that somehow has none fails closed."""

    async def cancel(remote: bool) -> bool:
        async with Client(build(home, remote=remote)) as client:
            answer = await client.call_tool("cancel", {"target": 99})
        return any("can only look" in getattr(part, "text", "") for part in answer.content)

    assert asyncio.run(cancel(remote=True))
    assert not asyncio.run(cancel(remote=False))


def test_the_way_back_keeps_every_parameter_and_names_only_this_issuer() -> None:
    from videochain.mcp.http import NamesIssuer

    async def nothing(*_: Any) -> None:
        return None

    names = NamesIssuer(nothing, "https://me.example", "https://me.example/")
    back = names._named(b"https://agent.example/cb?iss=https%3A%2F%2Fother&code=X&state=").decode()
    assert back == "https://agent.example/cb?code=X&state=&iss=https%3A%2F%2Fme.example%2F"
    assert names._named(b"https://me.example/allow?request=1") == b"https://me.example/allow?request=1"
