"""The approval page shows a post's options only through `declares`, in plain words, so each must show there."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import httpx
import pytest

from tests.factories import request
from videochain.platforms.registry import KITS
from videochain.platforms.tiktok import AUDITED_OPTION

NOT_IN_THE_POST = {AUDITED_OPTION}  # says something about the developer app, and who sees the post is shown


@pytest.mark.parametrize("name", ["youtube", "instagram", "tiktok", "facebook"])
def test_every_option_changes_what_the_person_reads(name: str, tmp_path: Path) -> None:
    clip = tmp_path / "v.mp4"
    clip.write_bytes(b"v")
    with httpx.Client() as http:
        platform = KITS[name].build(http, cast(Any, None), "1", lambda: datetime.now(UTC))
    plain = platform.declares(request(platform=name, file=clip))
    for option in platform.capabilities.options - NOT_IN_THE_POST:
        said = {
            platform.declares(request(platform=name, file=clip, options={option: v})) for v in ("true", "false", "5000")
        }
        assert said - {plain}, f"{name}: nobody would see that {option} was set"
