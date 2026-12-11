"""Start a built bundle the way a desktop app does, and check it answers.

    uv run python scripts/smoke_extension.py dist/video-chain.mcpb

It unpacks the bundle into a fresh folder, runs the exact command in its manifest (`uv run --frozen --no-dev
--directory <unpacked> server.py --home <folder>`), speaks MCP to it over stdio, lists the tools and calls
`setup`. The first start installs the dependencies, like a first start on a person's computer, and its time is
printed. The server gets a settings folder of its own and no keyring, so the check never reads the real one.

Then it starts it again as the app does right after installing, before the person has saved the form: every
field arrives as its bare placeholder, and the default folder has to work.

With `--clean` the first start has nothing to lean on, like a computer that never had uv or Python: it uses the
uv version Claude Desktop downloads when it finds none, its own Python, and an empty cache.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import subprocess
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
    "UV_PYTHON_INSTALL_DIR",
    "UV_PYTHON_PREFERENCE",
)
DESKTOP_UV = "0.9.7"  # read in Claude Desktop 19.9903.0 for Windows, Dec 11 2026: it fetches this when uv is missing
NO_KEYRING = {"PYTHON_KEYRING_BACKEND": "keyring.backends.fail.Keyring"}


def clean_computer(folder: Path) -> dict[str, str]:
    """The environment of a computer with no uv and no Python of its own."""
    where = "import uv; print(uv.find_uv_bin())"
    find = ["uv", "tool", "run", "--from", f"uv=={DESKTOP_UV}", "python", "-c", where]
    uv = Path(subprocess.run(find, check=True, capture_output=True, text=True).stdout.strip())  # noqa: S603  (fixed words)
    (folder / "bin").mkdir(parents=True)
    shutil.copy2(uv, folder / "bin" / uv.name)
    return {
        "PATH": os.pathsep.join([str(folder / "bin"), os.environ["PATH"]]),
        "UV_CACHE_DIR": str(folder / "cache"),
        "UV_PYTHON_INSTALL_DIR": str(folder / "python"),
        "UV_PYTHON_PREFERENCE": "only-managed",
    }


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
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--clean", action="store_true", help="start as on a computer with no uv and no Python")
    args = parser.parse_args()
    bundle = args.bundle.resolve()
    with tempfile.TemporaryDirectory(prefix="video-chain-smoke-", ignore_cleanup_errors=True) as tmp:
        unpacked, home = Path(tmp) / "extension", Path(tmp) / "home"
        if args.clean:
            os.environ.update(clean_computer(Path(tmp) / "clean"))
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
        if args.clean and not any(Path(os.environ["UV_PYTHON_INSTALL_DIR"]).glob("cpython-*")):
            raise SystemExit("the start used a Python of this computer, so it proved nothing about a clean one")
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
