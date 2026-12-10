"""`connect` over stdio, the way a desktop app runs the server: stdout is the protocol's channel, so the
words for the person (the sign-in address) must never land there."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

# The real server, started with the three things a test may not touch replaced: the browser, the keyring and
# the network. The sign-in "comes back" at once with a code, and the token endpoint answers with made-up tokens.
LAUNCHER = """\
import sys
import webbrowser

import httpx

from videochain.auth import oauth, secrets
from videochain.frontend import wiring
from videochain.mcp import server


def token_endpoint(request):
    return httpx.Response(200, json={"access_token": "made-up", "refresh_token": "made-up-too", "expires_in": 3600})


secrets.keyring_works = lambda: False
webbrowser.open = lambda url: True
oauth.wait_for_code = lambda state: "CODE"
wiring.http_client = lambda: httpx.Client(transport=httpx.MockTransport(token_endpoint))
sys.exit(server.main())
"""


def talk(home: Path, launcher: Path, env: dict[str, str], *requests: dict[str, Any]) -> tuple[list[str], str]:
    """Send JSON-RPC lines to the server's stdin; every line it wrote to stdout, and its stderr."""
    server = subprocess.Popen(  # noqa: S603
        [sys.executable, str(launcher), "--home", str(home)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env={**os.environ, **env},
    )
    assert server.stdin and server.stdout
    lines: list[str] = []
    try:
        for request in requests:
            server.stdin.write(json.dumps(request) + "\n")
            server.stdin.flush()
            if "id" in request:  # a request is answered before the next one goes in
                lines.append(server.stdout.readline())
        rest, errors = server.communicate(timeout=30)  # closes stdin, which ends the server
    finally:
        server.kill()
    return [line for line in [*lines, *rest.splitlines()] if line.strip()], errors


def test_connect_over_stdio_writes_only_protocol_messages_to_stdout(tmp_path: Path) -> None:
    launcher = tmp_path / "launcher.py"
    launcher.write_text(LAUNCHER, encoding="utf-8")
    env = {
        "VIDEOCHAIN_YOUTUBE_CLIENT_ID": "made-up.apps.googleusercontent.com",
        "VIDEOCHAIN_YOUTUBE_CLIENT_SECRET": "made-up-for-the-test",
        "VIDEOCHAIN_TIMEZONE": "America/Toronto",
    }
    hello = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}
    lines, errors = talk(
        tmp_path / "home",
        launcher,
        env,
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": hello},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "connect", "arguments": {"network": "youtube"}},
        },
    )
    messages = [json.loads(line) for line in lines]  # a stray line of words fails right here
    assert all(isinstance(m, dict) and m.get("jsonrpc") == "2.0" for m in messages)
    answer = next(m for m in messages if m.get("id") == 2)["result"]
    assert not answer["isError"] and "Connected youtube" in answer["content"][0]["text"]
    assert "Opening your browser" in errors  # the person's words went to stderr instead
    assert "made-up-for-the-test" not in errors and "made-up-for-the-test" not in "".join(lines)
