"""Build `dist/video-chain.mcpb`, the one-click desktop extension (Claude Desktop and other MCPB apps).

The bundle holds the source, `pyproject.toml` and `uv.lock`; the desktop app installs the dependencies with uv
on first start, so nothing compiled is shipped. Run from the repository root:

    uv run python scripts/build_extension.py
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

from videochain.mcp.server import TOOLS

ROOT = Path(__file__).resolve().parent.parent
STAGE = ROOT / "dist" / "extension"
OUT = ROOT / "dist" / "video-chain.mcpb"
COPY = ("pyproject.toml", "uv.lock", "README.md", "LICENSE", "SECURITY.md")
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc")


def stage() -> Path:
    if STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir(parents=True)
    for name in COPY:
        shutil.copy2(ROOT / name, STAGE / name)
    shutil.copytree(ROOT / "src", STAGE / "src", ignore=SKIP)
    shutil.copy2(ROOT / "extension" / "server.py", STAGE / "server.py")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    manifest = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))
    manifest["version"] = version
    listed = {tool["name"] for tool in manifest["tools"]}
    if listed != TOOLS:
        raise SystemExit(f"manifest.json lists other tools than the server has: {sorted(listed ^ TOOLS)}")
    (STAGE / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return STAGE


def main() -> int:
    folder = stage()
    npx = shutil.which("npx")
    if npx is None:
        print("npx (Node.js) is needed to pack the bundle", file=sys.stderr)
        return 1
    for step in (["validate", str(folder / "manifest.json")], ["pack", str(folder), str(OUT)]):
        subprocess.run([npx, "-y", "@anthropic-ai/mcpb@2.1.2", *step], check=True)  # noqa: S603
    print(f"Built {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
