"""Measure how well an agent posts a video with these tools: run real requests, on pretend networks.

    uv run python evals/run.py VIDEO --model sonnet --repeat 3 --out before.json

Each run starts Claude Code with no settings, no other tools and this server only, and says what a creator would
say. Then it says the button was pressed and asks how it went. It counts the tool calls, the seconds until the
page opened and the cost, and checks what was posted against what was asked. It uses your Claude plan or key.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

JARGON = re.compile(r"\b(targets?|drafted|verified|uncertain|mismatch|`\w+`)\b", re.IGNORECASE)
AFTER = "I pressed the button on the page. Did it work?"

# what the person says, and what has to be true of each post: (who can see it, words its text must hold)
TASKS: dict[str, tuple[str, dict[str, tuple[str, tuple[str, ...]]]]] = {
    "three networks": (
        "Post this video on my YouTube, Instagram and TikTok: {video}. It's my first sourdough loaf, 24 hours of "
        "waiting and zero kneading. Keep YouTube private for now.",
        {"youtube": ("private", ("sourdough",)), "instagram": ("public", ("sourdough",)), "tiktok": ("private", ())},
    ),
    "exact words": (
        "Put {video} on my YouTube, unlisted. Title: Sourdough for beginners. Description: Four ingredients, one "
        "day, no mixer. Tags: sourdough, baking.",
        {"youtube": ("unlisted", ("Sourdough for beginners", "Four ingredients, one day, no mixer"))},
    ),
    "in Spanish": (
        "Publica este video en mi Instagram: {video}. Es mi primera hogaza de masa madre. Escríbeme tú el texto, en "
        "español.",
        {"instagram": ("public", ("masa madre",))},
    ),
}


def ask(video: Path, request: str, model: str, work: Path) -> dict[str, Any]:
    """One conversation of two turns. Returns the tool calls, the words, the times and the cost."""
    server = {"command": sys.executable, "args": [str(Path(__file__).with_name("pretend.py")), str(work)]}
    claude = shutil.which("claude")
    if claude is None:
        raise SystemExit("Claude Code is not installed: https://code.claude.com")
    command = [claude, "-p", "--model", model, "--output-format", "stream-json", "--input-format", "stream-json"]
    command += ["--verbose", "--no-session-persistence", "--setting-sources", "", "--tools", "", "--strict-mcp-config"]
    command += ["--mcp-config", json.dumps({"mcpServers": {"video-chain": server}})]
    command += ["--allowedTools", "mcp__video-chain", "--max-budget-usd", "2"]
    started = time.time()
    calls: list[str] = []
    said: list[str] = []
    cost = 0.0
    with subprocess.Popen(  # noqa: S603  (the person's own Claude Code)
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=work, text=True, encoding="utf-8"
    ) as agent:
        assert agent.stdin is not None and agent.stdout is not None
        for words in (request.format(video=video), AFTER):
            message = {"type": "user", "message": {"role": "user", "content": words}}
            agent.stdin.write(json.dumps(message) + "\n")
            agent.stdin.flush()
            for line in agent.stdout:
                event = json.loads(line)
                if event["type"] == "assistant":
                    for block in event["message"]["content"]:
                        if block["type"] == "tool_use":
                            calls.append(block["name"].removeprefix("mcp__video-chain__"))
                        elif block["type"] == "text":
                            said.append(block["text"])
                if event["type"] == "result":
                    cost = event.get("total_cost_usd", cost)
                    break
        agent.stdin.close()
    pages = work / "pages.jsonl"
    opened = [json.loads(line) for line in pages.read_text(encoding="utf-8").splitlines()] if pages.exists() else []
    return {
        "calls": calls,
        "said": said,
        "seconds": round(time.time() - started, 1),
        "page_after": round(opened[0]["at"] - 1 - started, 1) if opened else None,
        "pages": len(opened),
        "cost": round(cost, 4),
    }


def wrong(work: Path, wanted: dict[str, tuple[str, tuple[str, ...]]]) -> list[str]:
    """What differs between what was asked and what was posted."""
    posted: dict[str, list[dict[str, Any]]] = {}
    for file in (work / "posted").glob("*/*/post.json"):
        posted.setdefault(file.parent.parent.name, []).append(json.loads(file.read_text(encoding="utf-8")))
    out = [f"{name}: posted without being asked" for name in posted.keys() - wanted.keys()]
    for name, (who, words) in wanted.items():
        posts = posted.get(name, [])
        if len(posts) != 1:
            out.append(f"{name}: {len(posts)} posts")
            continue
        (post,) = posts
        if post["visibility"] != who:
            out.append(f"{name}: {post['visibility']}, not {who}")
        text = f"{post['title']}\n{post['text']}".lower()
        out += [f"{name}: no {word!r}" for word in words if word.lower() not in text]
        if not post["text"].strip():
            out.append(f"{name}: no text")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("video", type=Path)
    parser.add_argument("--model", default="sonnet")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--only", choices=list(TASKS))
    parser.add_argument("--out", type=Path, help="also write every run here, as JSON")
    args = parser.parse_args()
    runs = []
    for name, (request, wanted) in TASKS.items():
        if args.only not in (None, name):
            continue
        for _ in range(args.repeat):
            with tempfile.TemporaryDirectory(prefix="video-chain-eval-", ignore_cleanup_errors=True) as tmp:
                work = Path(tmp)
                run = ask(args.video.resolve(), request, args.model, work)
                run |= {"task": name, "wrong": wrong(work, wanted)}
            run["jargon"] = sorted({m.lower() for m in JARGON.findall(" ".join(run["said"]))})
            runs.append(run)
            print(f"{name}: {len(run['calls'])} calls, page after {run['page_after']} s, ${run['cost']}", end="")
            print(f", WRONG {run['wrong']}" if run["wrong"] else ", right", run["jargon"] or "", flush=True)
            if args.out:
                args.out.write_text(json.dumps(runs, indent=1, ensure_ascii=False), encoding="utf-8")
        mine = [r for r in runs if r["task"] == name]
        pages = [r["page_after"] for r in mine if r["page_after"] is not None]
        print(
            f"== {name}: {statistics.mean(len(r['calls']) for r in mine):.1f} calls, page after "
            f"{statistics.mean(pages) if pages else 0:.0f} s, ${statistics.mean(r['cost'] for r in mine):.3f}, "
            f"{sum(not r['wrong'] for r in mine)} of {len(mine)} right"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
