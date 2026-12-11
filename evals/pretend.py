"""The MCP server with pretend networks and a pretend person, for `evals/run.py`. Nothing leaves this computer.

YouTube, Instagram and TikTok keep their real rules (who can see a post, what text they take, what the review
says) but write to a folder. The person is pretend too: when the approval page would open in a browser, this
script answers it. It only runs with the pretend networks, so it can never approve a real post.
"""

from __future__ import annotations

import json
import re
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from videochain.auth import secrets
from videochain.auth.tokens import TokenSet
from videochain.mcp import server
from videochain.platforms.local import LocalPlatform
from videochain.platforms.registry import KITS

NETWORKS = ("youtube", "instagram", "tiktok")


def pretend(name: str, folder: Path) -> Callable[..., Any]:
    real = KITS[name].build

    def build(http: httpx.Client, tokens: Any, account: str, now: Callable[[], datetime]) -> Any:
        rules = real(http, tokens, account, now)

        class Pretend(LocalPlatform):
            capabilities = replace(rules.capabilities, readback_fields=LocalPlatform.capabilities.readback_fields)
            validate = staticmethod(rules.validate)
            declares = staticmethod(rules.declares)

            def account_name(self) -> str:
                return "Bread at home (@breadathome)"

            def publish(self, request: Any, checkpoint: Any, save: Any) -> Any:
                return self._online(super().publish(request, checkpoint, save))

            def readback(self, remote_id: str) -> Any:
                return self._online(super().readback(remote_id))

            def _online(self, post: Any) -> Any:
                return replace(post, url=f"https://www.{name}.com/breadathome/{post.remote_id}")

        Pretend.name = name
        return Pretend(folder / name, now)

    return build


def person(log: Path) -> Callable[[str], bool]:
    """Opens the page, reads it and presses the button, like someone who likes what they see."""

    def answer(url: str) -> None:
        opened_at = time.time()
        page = httpx.get(url).text
        time.sleep(4)  # the page takes no answer before it can have been read
        digests = re.findall(r'name="digest" value="(\w+)"', page)
        origin = url.split("/approve/", 1)[0]
        httpx.post(url, data={"decision": "approve", "digest": digests}, headers={"Origin": origin})
        with log.open("a", encoding="utf-8") as file:
            file.write(json.dumps({"at": opened_at, "posts": len(digests)}) + "\n")

    def opened(url: str) -> bool:
        if not url.startswith("http://127.0.0.1:"):  # only its own page: never a network's sign-in
            return False
        threading.Thread(target=answer, args=(url,), daemon=True).start()
        return True

    return opened


def main() -> int:
    work = Path(sys.argv[1])
    home = work / "home"
    home.mkdir(parents=True, exist_ok=True)
    for name in NETWORKS:
        KITS[name] = replace(KITS[name], build=pretend(name, work / "posted"))
    config = home / "config.toml"
    if not config.exists():
        tables = "".join(f'\n[platforms.{n}]\nenabled = true\naccount = "1"\nclient_id = "pretend"\n' for n in NETWORKS)
        config.write_text(f'timezone = "America/Toronto"\n{tables}', encoding="utf-8")
    secrets.keyring_works = lambda: False  # never the person's real keys: these live in the run's own folder
    store = secrets.open_store(home)
    for name in NETWORKS:
        store.set(secrets.secret_name(name, "1", "token"), TokenSet("pretend").to_json())
    server.webbrowser.open = person(work / "pages.jsonl")  # type: ignore[assignment]
    return server.main(["--home", str(home)])


if __name__ == "__main__":
    sys.exit(main())
