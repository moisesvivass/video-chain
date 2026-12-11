"""The MCP server over Streamable HTTP, for agents that run in the cloud (Claude Duet and custom connectors,
Meta Muse, Grok, Manus, Poke, Lindy and others) or on another computer.

It listens on 127.0.0.1 only. A cloud agent reaches it through a tunnel the person runs (see
docs/agents/http-mode.md), and every request must carry one of the person's agent keys as a bearer token.

What guards it:
- An agent key on every request, checked in constant time against stored hashes; one key per agent, each
  revocable alone. A missing or wrong key gets 401 and nothing else.
- Host checking against DNS rebinding: only 127.0.0.1, localhost and the public name the person gives.
- A rate limit per key, so a looping agent cannot hammer the networks' APIs or the person's quota.
- An audit line per request (time, agent, method, path, status), with no bodies, keys or content.
- Approval stays with the person: the agent's `approve` call opens the approval page on this computer, never
  a card, because the holder of a key could answer its own card. No key can approve.
- A key reaches only the videos folder, and cannot start a sign-in (`remote` in `server.build`).
"""

from __future__ import annotations

import json
import time
from collections import deque
from collections.abc import Awaitable, Callable, MutableMapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..auth.agent_keys import AgentKeys

DEFAULT_PORT = 8790
PER_MINUTE = 120
AUDIT_FILE = "agent-audit.log"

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
    ) -> None:
        self.app = app
        self.keys = keys
        self.audit = audit
        self.per_minute = per_minute
        self.clock = clock
        self.recent: dict[str, deque[float]] = {}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)  # lifespan events pass through
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        auth = headers.get("authorization", "")
        key = auth[7:].strip() if auth[:7].lower() == "bearer " else ""
        name = self.keys.who(key) if key else None
        if name is None:
            await _answer(
                send,
                401,
                "an agent key is needed: make one with `videochain agents add NAME`",
                {"www-authenticate": 'Bearer realm="video-chain", error="invalid_token"'},
            )
            self._log("-", scope, 401)
            return
        if not self._allowed(name):
            await _answer(send, 429, "too many requests from this agent: wait a minute", {"retry-after": "60"})
            self._log(name, scope, 429)
            return
        status = 500

        async def watched(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = int(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, watched)
        finally:
            self._log(name, scope, status)

    def _allowed(self, name: str) -> bool:
        now = self.clock()
        window = self.recent.setdefault(name, deque())
        while window and window[0] <= now - 60:
            window.popleft()
        if len(window) >= self.per_minute:
            return False
        window.append(now)
        return True

    def _log(self, name: str, scope: Scope, status: int) -> None:
        when = datetime.now(UTC).isoformat(timespec="seconds")
        line = f"{when} agent={name!r} {scope.get('method', '?')} {scope.get('path', '?')} {status}\n"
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

    mcp_app = build(home, remote=True).streamable_http_app(
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(allowed_hosts=allowed_hosts(port, public_host)),
    )
    return Gate(mcp_app, AgentKeys(home), home / AUDIT_FILE)


def serve(home: Path, port: int, public_host: str | None) -> None:
    import uvicorn

    uvicorn.run(http_app(home, port, public_host), host="127.0.0.1", port=port, log_level="warning")
