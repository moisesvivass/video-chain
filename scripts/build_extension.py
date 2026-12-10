"""Build `dist/video-chain.mcpb`, the one-click desktop extension (Claude Desktop and other MCPB apps).

The bundle holds the source, `pyproject.toml` and `uv.lock`; the desktop app installs the dependencies with uv
on first start, so nothing compiled is shipped. Run from the repository root (needs Node.js 22 or newer):

    uv run python scripts/build_extension.py

It also writes `dist/video-chain.mcpb.sha256`, so a download can be checked against the release page.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

from videochain.mcp.server import TOOLS

ROOT = Path(__file__).resolve().parent.parent
STAGE = ROOT / "dist" / "extension"
OUT = ROOT / "dist" / "video-chain.mcpb"
MCPB = "@anthropic-ai/mcpb@2.1.2"
# Only what is named here ships: these files, `src/`, and the extension's own entry point, manifest and icon.
# README.md and LICENSE are needed to build the package on first start; the two policies travel with the code.
COPY = ("pyproject.toml", "uv.lock", "README.md", "LICENSE", "SECURITY.md", "PRIVACY.md")
EXTENSION = ("server.py", "icon.png")
# Never in a bundle, wherever it comes from: tests and dev files, caches, virtual environments, and anything that
# can hold a secret or a person's data. `stage` skips these and `check_bundle` refuses a bundle that has one.
FORBIDDEN = (
    "__pycache__",
    "*.py[cod]",
    "*.egg-info",
    ".venv",
    "venv",
    "node_modules",
    ".git",
    ".github",
    ".claude",
    ".*_cache",
    ".coverage",
    "htmlcov",
    "tests",
    "CLAUDE.md",
    ".env",
    ".env.*",
    "*.db",
    "*.db-wal",
    "*.db-shm",
    "*.sqlite3",
    "*.csv",
    "*.pem",
    "*.key",
    "secrets.json",
    "secret-names.json",
    "token.json",
    "client_secret*.json",
    "credentials*.json",
    "config.toml",
    ".DS_Store",
    "Thumbs.db",
)


def forbidden(path: str) -> bool:
    """Whether any part of this path, as it sits in the bundle, is something that must not ship."""
    return any(fnmatch.fnmatchcase(part, pattern) for part in Path(path).parts for pattern in FORBIDDEN)


def project_version(root: Path = ROOT) -> str:
    version: str = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    return version


def load_manifest(root: Path = ROOT) -> dict[str, object]:
    """The manifest, checked against the code it describes: same version as the package, same tools as the server."""
    manifest: dict[str, object] = json.loads((root / "extension" / "manifest.json").read_text(encoding="utf-8"))
    version = project_version(root)
    if manifest["version"] != version:
        raise SystemExit(
            f"extension/manifest.json says version {manifest['version']} and pyproject.toml says {version}: "
            "make them the same (docs/releasing.md)"
        )
    tools = manifest["tools"]
    assert isinstance(tools, list)
    listed = {tool["name"] for tool in tools}
    if listed != TOOLS:
        raise SystemExit(f"manifest.json lists other tools than the server has: {sorted(listed ^ TOOLS)}")
    return manifest


def stage(folder: Path = STAGE, root: Path = ROOT) -> Path:
    manifest = load_manifest(root)
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    for name in COPY:
        shutil.copy2(root / name, folder / name)
    for name in EXTENSION:
        shutil.copy2(root / "extension" / name, folder / name)
    shutil.copytree(root / "src", folder / "src", ignore=shutil.ignore_patterns(*FORBIDDEN))
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    return folder


def check_bundle(bundle: Path) -> list[str]:
    """The files in the packed bundle. Refuses one that carries something forbidden or lacks what a start needs."""
    with zipfile.ZipFile(bundle) as archive:
        names = sorted(info.filename for info in archive.infolist() if not info.is_dir())
    if bad := [name for name in names if forbidden(name)]:
        raise SystemExit(f"the bundle holds files that must not ship: {bad}")
    needed = {"manifest.json", "server.py", "icon.png", "pyproject.toml", "uv.lock", "src/videochain/__init__.py"}
    if missing := sorted(needed - set(names)):
        raise SystemExit(f"the bundle lacks: {missing}")
    return names


def write_checksum(bundle: Path) -> Path:
    """`<bundle>.sha256`, in the form `sha256sum -c` and `shasum -a 256 -c` read."""
    digest = hashlib.sha256(bundle.read_bytes()).hexdigest()
    out = bundle.with_name(bundle.name + ".sha256")
    out.write_text(f"{digest}  {bundle.name}\n", encoding="utf-8", newline="\n")
    return out


def main() -> int:
    folder = stage()
    npx = shutil.which("npx")
    if npx is None:
        print("npx (Node.js 22 or newer) is needed to pack the bundle", file=sys.stderr)
        return 1
    OUT.unlink(missing_ok=True)
    for step in (["validate", str(folder / "manifest.json")], ["pack", str(folder), str(OUT)]):
        subprocess.run([npx, "-y", MCPB, *step], check=True)  # noqa: S603
    names = check_bundle(OUT)
    checksum = write_checksum(OUT)
    size = OUT.stat().st_size
    print(f"Built {OUT}: {len(names)} files, {size / 1024:.0f} KB ({size} bytes)")
    print(f"Wrote {checksum}: {checksum.read_text(encoding='utf-8').split()[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
