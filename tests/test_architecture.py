"""The layering rules from docs/architecture.md, checked on the source itself."""

from __future__ import annotations

import ast
from pathlib import Path

PACKAGE = Path(__file__).parents[1] / "src" / "videochain"

ALLOWED = {
    "domain": {"domain"},
    "store": {"domain", "store"},
    "media": {"domain", "media"},
    "auth": {"domain", "auth"},
    "platforms": {"domain", "media", "platforms"},
    "recipe": {"domain", "media", "recipe"},
    "services": {"domain", "store", "media", "auth", "platforms", "recipe", "services"},
    # what both front ends share: wiring, what each command does, and its words
    "frontend": {"domain", "store", "media", "auth", "platforms", "recipe", "services", "config", "frontend"},
    "cli": {"domain", "store", "media", "auth", "platforms", "recipe", "services", "config", "frontend", "cli"},
    "config": {"domain", "config"},
    # the MCP server, beside the command line and never importing it
    "mcp": {"domain", "store", "media", "auth", "platforms", "recipe", "services", "config", "frontend", "mcp"},
}


def modules() -> list[Path]:
    return [p for p in PACKAGE.rglob("*.py") if p.parent != PACKAGE]


def imported_layers(path: Path) -> set[str]:
    layer_depth = len(path.relative_to(PACKAGE).parts) - 1  # packages between videochain and the file
    out: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level == 0 and module.startswith("videochain."):
                out.add(module.split(".")[1])
            elif node.level > layer_depth and module:
                out.add(module.split(".")[0])
            elif node.level:
                out.add(path.relative_to(PACKAGE).parts[0])
        elif isinstance(node, ast.Import):
            out |= {a.name.split(".")[1] for a in node.names if a.name.startswith("videochain.")}
    return out


def test_every_layer_imports_only_what_it_may() -> None:
    for path in modules():
        layer = path.relative_to(PACKAGE).parts[0]
        extra = imported_layers(path) - ALLOWED[layer]
        assert not extra, f"{path.relative_to(PACKAGE)} imports {sorted(extra)}"


def calls_platform_publish(path: Path) -> bool:
    """Any `<something>.publish(request, checkpoint, save)`: the shape of `Platform.publish`."""
    return any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "publish"
        and len(node.args) + len(node.keywords) == 3
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
    )


def test_only_the_publish_service_calls_platform_publish() -> None:
    callers = [path.relative_to(PACKAGE).as_posix() for path in modules() if calls_platform_publish(path)]
    assert callers == ["services/publish.py"]


def test_the_checker_sees_relative_imports() -> None:
    assert imported_layers(PACKAGE / "services" / "publish.py") >= {"domain", "media", "store", "services"}
