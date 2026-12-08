"""The Claude writer: one request per video, a few frames plus the notes, a typed answer.

Costs are bounded in code: a capped `max_tokens`, at most `MAX_FRAMES` small frames, notes cut at
`MAX_NOTES`. The service adds a daily cap on top. The API key never appears in an error message."""

from __future__ import annotations

import base64

import anthropic
from anthropic.types import ImageBlockParam, TextBlockParam
from pydantic import BaseModel, Field

from ..domain.models import Draft, Limits
from .brief import Brief, RecipeError

MODEL = "claude-haiku-5-5"
MAX_TOKENS = 2000
MAX_FRAMES = 6
MAX_NOTES = 2000

SYSTEM = """You write captions for short videos that one person posts on several platforms.
Write in the language of the person's notes. Say what the video shows and why it is worth watching,
plainly, in the person's voice. Do not invent facts that are not in the notes or the frames.
No hashtag walls: at most five tags, only where the platform uses them. Respect every limit given."""


class PlatformDraft(BaseModel):
    platform: str
    title: str = Field(description="Empty when the platform has no title.")
    text: str
    tags: list[str] = Field(default_factory=list, description="Without the # sign.")


class Suggestion(BaseModel):
    drafts: list[PlatformDraft]


def _limits_line(name: str, limits: Limits) -> str:
    parts = [f"title up to {limits.title_max} characters" if limits.title_max else "no title"]
    if limits.title_required:
        parts.append("title required")
    if limits.text_max:
        parts.append(f"text up to {limits.text_max} characters")
    return f"- {name}: " + ", ".join(parts)


def _prompt(brief: Brief) -> str:
    media = brief.media
    shape = "vertical" if media.is_vertical else "horizontal"
    return "\n".join(
        [
            f"The video: {media.duration_s:.0f} seconds, {shape}, {'with' if media.has_audio else 'without'} sound.",
            "The person's notes:",
            brief.notes.strip()[:MAX_NOTES] or "(none)",
            "",
            "Write one draft for each of these platforms:",
            *(_limits_line(name, limits) for name, limits in brief.platforms.items()),
        ]
    )


class ClaudeWriter:
    author = "claude"
    frames = 4

    def __init__(self, client: anthropic.Anthropic, model: str = MODEL, max_tokens: int = MAX_TOKENS) -> None:
        self.client, self.model, self.max_tokens = client, model, min(max_tokens, MAX_TOKENS)

    def write(self, brief: Brief) -> dict[str, Draft]:
        content: list[ImageBlockParam | TextBlockParam] = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": base64.b64encode(frame.read_bytes()).decode("ascii"),
                },
            }
            for frame in brief.frames[:MAX_FRAMES]
        ]
        content.append({"type": "text", "text": _prompt(brief)})
        try:
            message = self.client.messages.parse(
                model=self.model,
                max_tokens=self.max_tokens,
                system=SYSTEM,
                messages=[{"role": "user", "content": content}],
                output_format=Suggestion,
                output_config={"effort": "low"},
            )
        except anthropic.AuthenticationError:
            raise RecipeError("the Anthropic key was rejected: run `videochain connect claude`") from None
        except anthropic.RateLimitError:
            raise RecipeError("Anthropic rate limit reached: try again in a minute") from None
        except anthropic.APIStatusError as exc:
            raise RecipeError(f"Anthropic API error {exc.status_code}") from None
        except anthropic.APIConnectionError:
            raise RecipeError("cannot reach the Anthropic API") from None

        if message.stop_reason == "refusal":
            raise RecipeError("Claude declined to write captions for this video: write them by hand")
        if message.stop_reason == "max_tokens" or message.parsed_output is None:
            raise RecipeError("the answer was cut short: write the captions by hand or try again")
        drafts = {d.platform: Draft(0, d.text, d.title, tuple(d.tags)) for d in message.parsed_output.drafts}
        if missing := set(brief.platforms) - set(drafts):
            raise RecipeError(f"no draft came back for: {', '.join(sorted(missing))}")
        return {name: drafts[name] for name in brief.platforms}
