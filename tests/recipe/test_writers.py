from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import pytest

from tests.factories import media
from videochain.domain.models import Limits
from videochain.recipe.brief import Brief, RecipeError
from videochain.recipe.claude import MAX_TOKENS, ClaudeWriter
from videochain.recipe.manual import ManualWriter

SENTINEL_KEY = "sk-ant-SENTINEL-never-printed"


def brief(tmp_path: Path, frames: int = 2) -> Brief:
    stills = []
    for i in range(frames):
        still = tmp_path / f"f{i}.jpg"
        still.write_bytes(b"\xff\xd8 jpeg")
        stills.append(still)
    return Brief(
        notes="Cómo hago pan en casa\nCon harina y paciencia.",
        media=media(),
        frames=tuple(stills),
        platforms={"youtube": Limits(title_max=100, title_required=True), "tiktok": Limits(text_max=2200)},
    )


def reply(payload: dict[str, Any], stop_reason: str = "end_turn") -> dict[str, Any]:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-5-5",
        "content": [{"type": "text", "text": json.dumps(payload)}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 10},
    }


def writer(status: int, body: dict[str, Any], seen: list[dict[str, Any]]) -> ClaudeWriter:
    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(json.loads(request.content))
        return httpx2.Response(status, json=body)

    client = anthropic.Anthropic(
        api_key=SENTINEL_KEY, http_client=httpx2.Client(transport=httpx2.MockTransport(handler)), max_retries=0
    )
    return ClaudeWriter(client, max_tokens=10_000)


GOOD = {
    "drafts": [
        {"platform": "youtube", "title": "Pan en casa", "text": "Pan con harina y paciencia.", "tags": ["pan"]},
        {"platform": "tiktok", "title": "", "text": "Pan casero", "tags": []},
    ]
}


def test_claude_writes_one_draft_per_platform(tmp_path: Path) -> None:
    seen: list[dict[str, Any]] = []
    drafts = writer(200, reply(GOOD), seen).write(brief(tmp_path))
    assert drafts["youtube"].title == "Pan en casa" and drafts["youtube"].tags == ("pan",)
    assert list(drafts) == ["youtube", "tiktok"]
    sent = seen[0]
    assert sent["model"] == "claude-haiku-5-5" and sent["max_tokens"] == MAX_TOKENS  # capped
    assert sent["output_config"]["effort"] == "low"
    assert not {"temperature", "top_p", "top_k"} & set(sent)
    kinds = [block["type"] for block in sent["messages"][0]["content"]]
    assert kinds == ["image", "image", "text"]


def test_a_refusal_is_an_error_not_a_draft(tmp_path: Path) -> None:
    with pytest.raises(RecipeError, match="declined"):
        writer(200, reply(GOOD, "refusal"), []).write(brief(tmp_path))


def test_a_missing_platform_is_an_error(tmp_path: Path) -> None:
    partial = {"drafts": GOOD["drafts"][:1]}
    with pytest.raises(RecipeError, match="tiktok"):
        writer(200, reply(partial), []).write(brief(tmp_path))


@pytest.mark.parametrize(
    ("status", "match"), [(401, "rejected"), (429, "rate limit"), (500, "error 500"), (529, "error 529")]
)
def test_api_errors_never_show_the_key(tmp_path: Path, status: int, match: str) -> None:
    body = {"type": "error", "error": {"type": "x", "message": f"bad key {SENTINEL_KEY}"}}
    with pytest.raises(RecipeError, match=match) as err:
        writer(status, body, []).write(brief(tmp_path))
    assert "SENTINEL" not in str(err.value)
    assert "videochain" not in str(err.value)  # it can reach a chat: no terminal command in it
    assert err.value.__cause__ is None and err.value.__suppress_context__


def test_manual_writer_uses_the_notes(tmp_path: Path) -> None:
    drafts = ManualWriter().write(brief(tmp_path, frames=0))
    assert drafts["youtube"].title == "Cómo hago pan en casa"
    assert drafts["tiktok"].text.startswith("Cómo hago pan en casa\nCon harina")
