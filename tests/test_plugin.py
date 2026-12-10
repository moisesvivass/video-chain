"""The Claude Code plugin's files: they parse, agree with the package and with the desktop extension, and start
the same server the same way. `claude plugin validate . --strict` checks the format itself; this checks the
facts that command cannot know."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import Any

import videochain
from videochain.config.settings import HOME_ENV
from videochain.frontend.onboard import NETWORKS, TIMEZONE_ENV, env_name
from videochain.mcp.server import TOOLS

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / ".claude-plugin" / "plugin.json"
MARKETPLACE = ROOT / ".claude-plugin" / "marketplace.json"
EXTENSION = ROOT / "extension" / "manifest.json"
SKILL = ROOT / "skills" / "publish-video" / "SKILL.md"
SERVER = "video-chain"
OPTION = re.compile(r"\$\{user_config\.(\w+)\}")
# The network adapters the plugin sets up. Instagram signs in and uploads through Meta's hosts.
ADAPTERS = ("youtube.py", "meta.py", "tiktok.py")


def read(path: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def server() -> dict[str, Any]:
    found: dict[str, Any] = read(PLUGIN)["mcpServers"][SERVER]
    return found


def test_versions_match_the_package() -> None:
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    (entry,) = read(MARKETPLACE)["plugins"]
    assert videochain.__version__ == version
    assert read(PLUGIN)["version"] == version
    assert entry["version"] == version


def test_marketplace_lists_this_repository_as_the_plugin() -> None:
    plugin, marketplace = read(PLUGIN), read(MARKETPLACE)
    (entry,) = marketplace["plugins"]
    assert entry["name"] == plugin["name"] == "video-chain"
    assert entry["source"] == "./"
    assert marketplace["owner"]["name"]


def test_server_starts_from_the_plugin_folder_with_the_locked_dependencies() -> None:
    config = server()
    assert config["command"] == "uv"
    assert config["args"] == ["run", "--frozen", "--no-dev", "--directory", "${CLAUDE_PLUGIN_ROOT}", "videochain-mcp"]
    scripts = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["scripts"]
    assert "videochain-mcp" in scripts
    # The environment survives plugin updates, and nothing is written into the install folder.
    assert config["env"]["UV_PROJECT_ENVIRONMENT"].startswith("${CLAUDE_PLUGIN_DATA}/")


def test_home_is_shared_with_the_desktop_extension() -> None:
    """The folder goes in through the environment, where `~` is expanded; `--home` takes a path as it is."""
    config, option = server(), read(PLUGIN)["userConfig"]["home"]
    assert "--home" not in config["args"]
    assert config["env"][HOME_ENV] == "${user_config.home}"
    assert option["type"] == "directory"
    assert option["default"] == "~/video-chain"
    assert read(EXTENSION)["user_config"]["home"]["default"] == "${HOME}/video-chain"


def test_env_names_match_the_extension_and_the_server() -> None:
    env = {name: value for name, value in server()["env"].items() if name.startswith("VIDEOCHAIN_")}
    theirs = read(EXTENSION)["server"]["mcp_config"]["env"]
    assert {name: value for name, value in env.items() if name != HOME_ENV} == theirs
    apps = {env_name(network, what) for network in NETWORKS for what in ("CLIENT_ID", "CLIENT_SECRET")}
    expected = {TIMEZONE_ENV} | apps
    assert set(theirs) == expected


def test_options_match_the_extension() -> None:
    ours, theirs = read(PLUGIN)["userConfig"], read(EXTENSION)["user_config"]
    assert set(ours) == set(theirs)
    for key, option in ours.items():
        assert option["type"] == theirs[key]["type"], key
        assert option["title"] == theirs[key]["title"], key
        assert option.get("sensitive", False) == theirs[key].get("sensitive", False), key
        # Every option is optional, so the server starts and `setup` can say what is missing.
        assert not option.get("required", False), key
    assert {key for key, option in ours.items() if option.get("sensitive")} == {
        key for key in ours if key.endswith("_secret")
    }


def test_every_option_is_used_and_declared() -> None:
    used = set(OPTION.findall(json.dumps(server())))
    assert used == set(read(PLUGIN)["userConfig"])


def test_secrets_reach_only_the_server_environment() -> None:
    config = server()
    secret = {key for key, option in read(PLUGIN)["userConfig"].items() if option.get("sensitive")}
    assert not secret & set(OPTION.findall(json.dumps(config["args"])))
    assert not secret & set(OPTION.findall(SKILL.read_text(encoding="utf-8")))


def test_network_hosts_cover_what_the_adapters_call() -> None:
    called: set[str] = set()
    for name in ADAPTERS:
        source = (ROOT / "src" / "videochain" / "platforms" / name).read_text(encoding="utf-8")
        called |= set(re.findall(r"https://([a-z0-9.-]+\.[a-z]+)", source))
    declared = set(read(PLUGIN)["network"]["hosts"])
    assert called - {"www.youtube.com"} <= declared  # www.youtube.com is only the link to the finished video
    assert declared <= called


def test_skill_names_real_tools() -> None:
    text = SKILL.read_text(encoding="utf-8")
    front = text.split("---")[1]
    assert "name: publish-video" in front
    assert "description:" in front
    body = text.split("---", 2)[2]
    named = set(re.findall(r"`([a-z]+)`", body))
    assert {"setup", "connect", "add", "draft", "edit", "show", "approve", "publish"} <= named
    assert named <= TOOLS


def test_layout_keeps_the_repository_usable() -> None:
    # A top-level bin/ stops claude.ai and Cowork from installing the plugin.
    assert not (ROOT / "bin").exists()
    # A .mcp.json at the root would also load as this repository's own project server, with no plugin folder.
    assert not (ROOT / ".mcp.json").exists()
