"""Start a built bundle the way a desktop app does, and check it answers.

    uv run python scripts/smoke_extension.py dist/video-chain.mcpb

It unpacks the bundle into a fresh folder, runs the exact command in its manifest (`uv run --frozen --no-dev
--directory <unpacked> server.py --home <folder>`), speaks MCP to it over stdio, lists the tools and calls
`setup`. The first start installs the dependencies, like a first start on a person's computer, and its time is
printed. The server gets a settings folder of its own and no keyring, so the check never reads the real one.

Then it starts it again as the app does right after installing, before the person has saved the form: every
field arrives as its bare placeholder, and the default folder has to work.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from mcp import Client
from mcp.client.stdio import StdioServerParameters
from mcp_types import TextContent

# What the server needs from the machine to start at all; everything else comes from the manifest.
PASS_ON = (
    "PATH",
    "HOME",
    "USERPROFILE",
    "SYSTEMROOT",
    "APPDATA",
    "LOCALAPPDATA",
    "TEMP",
    "TMP",
    "UV_LINK_MODE",
    "UV_CACHE_DIR",
)
NO_KEYRING = {"PYTHON_KEYRING_BACKEND": "keyring.backends.fail.Keyring"}


def launch(unpacked: Path, home: Path, *, saved: bool = True) -> StdioServerParameters:
    """The manifest's own command, with the two values a desktop app fills in. A form field left empty stays
    as its bare `${user_config.x}` placeholder, which is what some apps pass; not `saved`, all of them do, and
    `home` is then the person's own home folder."""
    manifest = json.loads((unpacked / "manifest.json").read_text(encoding="utf-8"))
    config = manifest["server"]["mcp_config"]
    fill = {"${__dirname}": str(unpacked)}
    env = {name: os.environ[name] for name in PASS_ON if name in os.environ}
    if saved:
        fill |= {"${user_config.home}": str(home), "${user_config.timezone}": "UTC"}
    else:
        env |= {"HOME": str(home), "USERPROFILE": str(home)}
    env |= {name: fill.get(value, value) for name, value in config.get("env", {}).items()}
    args = [fill.get(arg, arg) for arg in config["args"]]
    return StdioServerParameters(command=config["command"], args=args, env=env | NO_KEYRING)


async def check(params: StdioServerParameters, expected: set[str]) -> tuple[float, str]:
    started = time.monotonic()
    async with Client(params) as client:
        tools = {tool.name for tool in (await client.list_tools()).tools}
        ready = time.monotonic() - started
        if tools != expected:
            raise SystemExit(f"the server's tools differ from the manifest's: {sorted(tools ^ expected)}")
        result = await client.call_tool("setup", {})
        answer = "\n".join(part.text for part in result.content if isinstance(part, TextContent))
        if result.is_error or "video-chain set up" not in answer:
            raise SystemExit(f"`setup` did not answer as expected:\n{answer}")
    return ready, answer


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    bundle = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="video-chain-smoke-", ignore_cleanup_errors=True) as tmp:
        unpacked, home = Path(tmp) / "extension", Path(tmp) / "home"
        with zipfile.ZipFile(bundle) as archive:
            archive.extractall(unpacked)  # our own bundle, built a moment ago
        manifest = json.loads((unpacked / "manifest.json").read_text(encoding="utf-8"))
        params = launch(unpacked, home)
        print("Starting:", params.command, " ".join(params.args))
        ready, answer = asyncio.run(check(params, {tool["name"] for tool in manifest["tools"]}))
        print(f"First start, to the tool list: {ready:.1f} s")
        print(answer)
        person = Path(tmp) / "person"
        person.mkdir()
        again, _ = asyncio.run(check(launch(unpacked, person, saved=False), {t["name"] for t in manifest["tools"]}))
        print(f"Second start, with the form never saved: {again:.1f} s")
        if not (person / "video-chain" / "config.toml").is_file():
            raise SystemExit("with the form never saved, the settings did not land in the default folder")
        dev_tools = {p.name for p in (unpacked / ".venv").rglob("*")} & {"pytest", "mypy", "ruff", "hypothesis"}
        if dev_tools:
            raise SystemExit(f"the start installed developer tools: {sorted(dev_tools)}")
    print(f"OK: {bundle.name} {manifest['version']} starts and answers")
    return 0


if __name__ == "__main__":
    sys.exit(main())
