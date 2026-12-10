"""Print the release notes for a tag: that version's section of CHANGELOG.md. Used by the release workflow.

    uv run python scripts/release_notes.py v0.2.0

It refuses a tag that is not `v` plus the version in `pyproject.toml`, and a version with no changelog
section, so a release never goes out under the wrong number or with empty notes. `--dry-run` is for building
without publishing: with no section for the version yet, it prints the `[Unreleased]` one instead.
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def project_version(root: Path = ROOT) -> str:
    version: str = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    return version


def section(changelog: str, name: str) -> str:
    """The body under `## [name]`, up to the next `## ` heading. Empty when there is no such section."""
    body: list[str] = []
    inside = False
    for line in changelog.splitlines():
        if line.startswith("## "):
            if inside:
                break
            inside = re.fullmatch(rf"## \[{re.escape(name)}\]( - \S+)?", line.strip()) is not None
        elif inside:
            body.append(line)
    return "\n".join(body).strip()


def notes(tag: str, root: Path = ROOT, dry_run: bool = False) -> str:
    version = project_version(root)
    if tag != f"v{version}":
        raise SystemExit(f"the tag is {tag!r} and pyproject.toml says version {version}: it must be v{version}")
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    found = section(changelog, version)
    if not found and dry_run:
        print(f"CHANGELOG.md has no [{version}] section yet: showing [Unreleased]", file=sys.stderr)
        found = section(changelog, "Unreleased")
    if not found:
        raise SystemExit(f"CHANGELOG.md has no text under `## [{version}]`: write it before tagging")
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("tag", nargs="?", help="the tag being released; default: v plus the project's version")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")  # type: ignore[union-attr]
    print(notes(args.tag or f"v{project_version()}", dry_run=args.dry_run))
    return 0


if __name__ == "__main__":
    sys.exit(main())
