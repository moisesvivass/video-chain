"""The desktop extension's manifest and build script: what ships, under which version, and what never ships."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import struct
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))
REPO = "https://github.com/moisesvivass/video-chain"


def script(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build = script("build_extension")
release_notes = script("release_notes")


def copy_of_repo(tmp_path: Path, version: str = "9.9.9", manifest_version: str = "9.9.9") -> Path:
    """A small stand-in for the repository, with the real manifest and source."""
    root = tmp_path / "repo"
    (root / "extension").mkdir(parents=True)
    for name in build.COPY:
        (root / name).write_text(f"{name}\n", encoding="utf-8")
    (root / "pyproject.toml").write_text(f'[project]\nname = "video-chain"\nversion = "{version}"\n', encoding="utf-8")
    for name in build.EXTENSION:
        shutil.copy2(ROOT / "extension" / name, root / "extension" / name)
    manifest = {**MANIFEST, "version": manifest_version}
    (root / "extension" / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    shutil.copytree(ROOT / "src", root / "src", ignore=shutil.ignore_patterns("__pycache__"))
    return root


def test_the_manifest_starts_the_server_without_developer_tools() -> None:
    config = MANIFEST["server"]["mcp_config"]
    assert config["command"] == "uv"
    assert config["args"] == [
        *("run", "--frozen", "--no-dev", "--directory", "${__dirname}"),
        *("server.py", "--home", "${user_config.home}"),
    ]


def test_the_extension_turns_on_without_filling_in_the_form() -> None:
    """Claude Desktop leaves an extension off after installing it while a required field was never saved, even
    one with a default (seen live on Dec 10 2026)."""
    assert [key for key, field in MANIFEST["user_config"].items() if field.get("required")] == []


@pytest.mark.parametrize("given", ["", " ", "${user_config.home}", "${HOME}/video-chain"])
def test_an_unsaved_folder_is_the_forms_default(given: str, tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("extension_server", ROOT / "extension" / "server.py")
    assert spec is not None and spec.loader is not None
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)
    assert entry.arguments(["--home", given], tmp_path) == ["--home", str(tmp_path / "video-chain")]
    assert entry.arguments(["--home", "D:/posts"], tmp_path) == ["--home", "D:/posts"]


def test_the_settings_form_keeps_the_names_the_code_reads() -> None:
    """The form's keys and the environment names are a contract with `frontend/onboard.py` and with installs
    that already hold values under these keys."""
    assert list(MANIFEST["user_config"]) == [
        *("home", "timezone", "youtube_client_id", "youtube_client_secret"),
        *("meta_app_id", "meta_app_secret", "tiktok_client_key", "tiktok_client_secret"),
    ]
    assert MANIFEST["server"]["mcp_config"]["env"] == {
        "VIDEOCHAIN_TIMEZONE": "${user_config.timezone}",
        "VIDEOCHAIN_YOUTUBE_CLIENT_ID": "${user_config.youtube_client_id}",
        "VIDEOCHAIN_YOUTUBE_CLIENT_SECRET": "${user_config.youtube_client_secret}",
        "VIDEOCHAIN_META_CLIENT_ID": "${user_config.meta_app_id}",
        "VIDEOCHAIN_META_CLIENT_SECRET": "${user_config.meta_app_secret}",
        "VIDEOCHAIN_TIKTOK_CLIENT_ID": "${user_config.tiktok_client_key}",
        "VIDEOCHAIN_TIKTOK_CLIENT_SECRET": "${user_config.tiktok_client_secret}",
    }
    for key, field in MANIFEST["user_config"].items():
        assert field.get("sensitive", False) == key.endswith("_secret"), key  # every secret is masked


def test_the_manifest_is_honest_and_its_links_can_be_clicked() -> None:
    assert MANIFEST["author"] == {"name": "Moises Vivas", "url": "https://github.com/moisesvivass"}
    assert MANIFEST["privacy_policies"] == [f"{REPO}/blob/main/PRIVACY.md"]
    assert (ROOT / "PRIVACY.md").exists()
    assert "posts arrive private" in MANIFEST["long_description"]  # the TikTok limit, said before installing
    for key, guide in (("youtube_client_id", "youtube"), ("meta_app_id", "meta"), ("tiktok_client_key", "tiktok")):
        assert f"{REPO}/blob/main/docs/setup/{guide}.md" in MANIFEST["user_config"][key]["description"]
        assert (ROOT / "docs" / "setup" / f"{guide}.md").exists()


def test_the_icon_is_a_512_pixel_png() -> None:
    data = (ROOT / "extension" / MANIFEST["icon"]).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", data[16:24]) == (512, 512)


def test_the_manifest_has_the_version_of_the_package() -> None:
    assert MANIFEST["version"] == build.project_version()


def test_the_build_stops_when_the_two_versions_differ(tmp_path: Path) -> None:
    root = copy_of_repo(tmp_path, version="1.2.3", manifest_version="1.2.2")
    with pytest.raises(SystemExit, match=r"1\.2\.2 and pyproject\.toml says 1\.2\.3"):
        build.stage(tmp_path / "stage", root)
    assert not (tmp_path / "stage").exists()  # nothing half-built is left to pack


def test_the_build_stops_when_the_manifest_lists_other_tools(tmp_path: Path) -> None:
    root = copy_of_repo(tmp_path)
    path = root / "extension" / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["tools"].append({"name": "delete_everything", "description": "Not a tool."})
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(SystemExit, match="delete_everything"):
        build.stage(tmp_path / "stage", root)


def test_the_staged_bundle_holds_only_what_a_start_needs(tmp_path: Path) -> None:
    root = copy_of_repo(tmp_path)
    package = root / "src" / "videochain"
    for stray in (
        ".env",
        "chain.db",
        "secrets.json",
        "token.json",
        "notes.csv",
        "__pycache__/x.pyc",
        "tests/test_x.py",
    ):
        (package / stray).parent.mkdir(parents=True, exist_ok=True)
        (package / stray).write_text("must not ship", encoding="utf-8")
    (root / "tests").mkdir()
    (root / ".env").write_text("must not ship", encoding="utf-8")
    folder = build.stage(tmp_path / "stage", root)
    shipped = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    assert not [name for name in shipped if build.forbidden(name)]
    assert {n for n in shipped if "/" not in n} == {*build.COPY, *build.EXTENSION, "manifest.json"}
    assert "src/videochain/mcp/server.py" in shipped
    assert json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["version"] == "9.9.9"


@pytest.mark.parametrize(
    "name",
    [
        ".env",
        "src/.env.local",
        "src/videochain/chain.db",
        "tests/test_x.py",
        "src/videochain/__pycache__/x.cpython-312.pyc",
        ".venv/pyvenv.cfg",
        "secrets.json",
        "client_secret_1.json",
        ".ruff_cache/x",
        "CLAUDE.md",
    ],
)
def test_a_packed_bundle_with_a_file_that_must_not_ship_is_refused(tmp_path: Path, name: str) -> None:
    bundle = tmp_path / "video-chain.mcpb"
    with zipfile.ZipFile(bundle, "w") as archive:
        for needed in ("manifest.json", "server.py", "icon.png", "pyproject.toml", "uv.lock"):
            archive.writestr(needed, "x")
        archive.writestr("src/videochain/__init__.py", "x")
        archive.writestr(name, "x")
    with pytest.raises(SystemExit, match="must not ship"):
        build.check_bundle(bundle)


def test_a_packed_bundle_that_lacks_its_entry_point_is_refused(tmp_path: Path) -> None:
    bundle = tmp_path / "video-chain.mcpb"
    with zipfile.ZipFile(bundle, "w") as archive:
        archive.writestr("manifest.json", "x")
    with pytest.raises(SystemExit, match=r"lacks: .*server\.py"):
        build.check_bundle(bundle)


def test_the_checksum_file_is_what_sha256sum_reads(tmp_path: Path) -> None:
    bundle = tmp_path / "video-chain.mcpb"
    bundle.write_bytes(b"a bundle")
    out = build.write_checksum(bundle)
    assert out.name == "video-chain.mcpb.sha256"
    assert out.read_bytes() == f"{hashlib.sha256(b'a bundle').hexdigest()}  video-chain.mcpb\n".encode()


CHANGELOG = """\
# Changelog

## [Unreleased]

### Added

- Something not out yet.

## [1.2.3] - 2026-12-10

### Added

- The desktop extension.

## [1.2.2]

Older.
"""


def release_repo(tmp_path: Path, version: str = "1.2.3") -> Path:
    (tmp_path / "pyproject.toml").write_text(f'[project]\nversion = "{version}"\n', encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")
    return tmp_path


def test_release_notes_are_that_versions_changelog_section(tmp_path: Path) -> None:
    assert release_notes.notes("v1.2.3", release_repo(tmp_path)) == "### Added\n\n- The desktop extension."
    assert release_notes.notes("v1.2.2", release_repo(tmp_path, "1.2.2")) == "Older."


@pytest.mark.parametrize("tag", ["v1.2.4", "1.2.3", "v1.2", "release", "v1.2.3; echo"])
def test_a_tag_that_is_not_the_packages_version_is_refused(tmp_path: Path, tag: str) -> None:
    with pytest.raises(SystemExit, match=r"it must be v1\.2\.3"):
        release_notes.notes(tag, release_repo(tmp_path))


def test_a_version_with_no_changelog_section_is_refused(tmp_path: Path) -> None:
    root = release_repo(tmp_path, "2.0.0")
    with pytest.raises(SystemExit, match=r"no text under `## \[2\.0\.0\]`"):
        release_notes.notes("v2.0.0", root)
    # a dry run shows what is coming
    assert "Something not out yet" in release_notes.notes("v2.0.0", root, dry_run=True)


def test_the_real_changelog_has_notes_for_the_current_version_or_for_what_is_next() -> None:
    assert release_notes.notes(f"v{build.project_version()}", dry_run=True)
