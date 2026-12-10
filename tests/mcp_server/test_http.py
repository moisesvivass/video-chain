"""HTTP mode for agents in the cloud: only an agent key gets in, each key can be revoked alone, a looping
agent is slowed down, and the audit log never holds a key or content."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from mcp import Client

from tests.cli.test_cli import run
from videochain.auth.agent_keys import PREFIX, AgentKeyError, AgentKeys
from videochain.mcp.http import AUDIT_FILE, Gate, allowed_hosts, http_app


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


def test_the_audit_log_names_the_agent_never_the_key_or_content(tmp_path: Path) -> None:
    gate, key = _gate(tmp_path)
    _post(gate, {"Authorization": f"Bearer {key}"})
    _post(gate, {"Authorization": "Bearer vck_wrong"})
    log = (tmp_path / AUDIT_FILE).read_text(encoding="utf-8")
    assert "agent='Muse' POST /mcp 200" in log and "agent='-' POST /mcp 401" in log
    assert key not in log and "vck_wrong" not in log and "post body" not in log


def test_an_agent_with_a_key_uses_the_tools_over_http(home: Path) -> None:
    """The real server on a real port, through the real Streamable HTTP transport, behind the gate."""
    import socket
    import threading
    import time

    import httpx2
    import uvicorn
    from mcp.client.streamable_http import streamable_http_client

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
    url = f"http://127.0.0.1:{port}/mcp"

    async def go(headers: dict[str, str]) -> tuple[list[str], str]:
        async with (
            httpx2.AsyncClient(headers=headers, timeout=30) as http,
            Client(streamable_http_client(url, http_client=http)) as client,
        ):
            tools = (await client.list_tools()).tools
            setup = await client.call_tool("setup", {})
            return [t.name for t in tools], json.dumps(setup.model_dump(mode="json"))

    try:
        names, setup = asyncio.run(go({"Authorization": f"Bearer {key}"}))
        assert "approve" in names and "video-chain set up" in setup
        with pytest.raises(Exception):  # noqa: B017 - any failure: no key, no session
            asyncio.run(go({}))
    finally:
        server.should_exit = True
        thread.join(10)
