"""The approval page: the person approves a target in their own browser, with the video in front of them.
The same pages ask the person the other questions only they can answer (is the post on the network? keep a
post that came out different?), so nothing needs a terminal.

The way every approval is asked for, unless the person turned on cards. The page is served on this computer
only (127.0.0.1), at an address with a random one-time code that the agent never sees: the server opens the
browser itself and tells the agent only that a page opened. So the person, not the agent, approves.

What the page guards against:
- Another website in the same browser posting an approval: the form is accepted only from the page's own
  origin (the `Origin` header), and the address code is unguessable (256 bits).
- DNS rebinding (a site pointing its own name at 127.0.0.1): requests must name 127.0.0.1 and this port in
  their `Host` header.
- An old page approving a changed post: the page carries the approval digest of what it shows, and the
  approval is refused if the target changed since.
- Replays: each page decides once, then its code is spent; an unanswered page expires.
- Framing, scripts and referrers: no JavaScript, a strict Content-Security-Policy, no framing, and no
  referrer to any other site.
"""

from __future__ import annotations

import html
import mimetypes
import re
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

EXPIRES_AFTER = 15 * 60  # seconds an unanswered page stays valid
MAX_FORM = 2048  # bytes: the form holds a choice, the digest and at most one short line of text
MAX_TEXT = 300
_CHUNK = 1 << 16
_RANGE = re.compile(r"bytes=(\d*)-(\d*)$")

Decide = Callable[[int, str], str]
"""Approve target N for digest D, and return a sentence for the person. Raises on a refusal."""

DECLINE = "decline"  # the choice every question has: change nothing


@dataclass(frozen=True)
class Question:
    """One question for the person. `answer(choice, text)` acts on any choice but DECLINE and returns a
    sentence for them; it raises on a refusal."""

    title: str
    lead: str
    choices: tuple[tuple[str, str], ...]  # (value, button label); the first is the main one
    answer: Callable[[str, str], str]
    done_title: str = "Done"
    field: str | None = None  # the label of an optional one-line text box
    note: str = ""


@dataclass
class Pending:
    target: int
    digest: str
    lines: list[str]
    video: Path
    expires: float
    question: Question
    outcome: str | None = None  # the choice made, "declined", or the refusal shown to the person
    done: threading.Event = field(default_factory=threading.Event)


class ApprovalPages:
    """Serves approval pages on 127.0.0.1 from a background thread, started on the first page."""

    def __init__(self, decide: Decide, clock: Callable[[], float] = time.monotonic) -> None:
        self._decide = decide
        self._clock = clock
        self._pending: dict[str, Pending] = {}
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None

    @property
    def origin(self) -> str:
        assert self._server is not None
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    def open(self, target: int, digest: str, lines: list[str], video: Path) -> str:
        """Register an approval page for exactly this review and return its address. Any earlier page for
        the same target is withdrawn, so only the newest review can be approved."""
        question = Question(
            title="Approve this post?",
            lead="This is exactly what will be published. Nothing goes out until you approve it here. Once you do, "
            "it goes out at its time, or as soon as video-chain runs if it has none.",
            choices=(("approve", "Approve and allow publishing"), (DECLINE, "Not now")),
            answer=lambda choice, text: self._decide(target, digest),
            done_title="Approved",
            note=f"Approval code {digest[:12]}. If anything changes before it goes out, this approval is "
            "cancelled and you are asked again.",
        )
        return self.ask(target, lines, video, question, digest)

    def ask(self, target: int, lines: list[str], video: Path, question: Question, digest: str = "") -> str:
        """Register a page that asks the person `question` about a target, and return its address."""
        self._start()
        digest = digest or secrets.token_hex(16)
        code = secrets.token_urlsafe(32)
        with self._lock:
            self._drop_expired()
            for old, pending in list(self._pending.items()):
                if pending.target == target and pending.outcome is None:
                    pending.outcome = "replaced by a newer page"
                    pending.done.set()
                    del self._pending[old]
            self._pending[code] = Pending(target, digest, lines, video, self._clock() + EXPIRES_AFTER, question)
        return f"{self.origin}/approve/{code}"

    def wait(self, url: str, timeout: float) -> str | None:
        """The outcome of the page at `url`, waiting up to `timeout` seconds; None if still open."""
        code = url.rsplit("/", 1)[-1]
        with self._lock:
            pending = self._pending.get(code)
        if pending is None:
            return None
        pending.done.wait(timeout)
        return pending.outcome

    def close(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    def _start(self) -> None:
        if self._server is not None:
            return
        pages = self

        class Handler(_Handler):
            owner = pages

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, name="approval-page", daemon=True).start()

    def _drop_expired(self) -> None:
        now = self._clock()
        for code, pending in list(self._pending.items()):
            if pending.expires <= now:
                if pending.outcome is None:
                    pending.outcome = "expired"
                    pending.done.set()
                del self._pending[code]

    def _take(self, code: str) -> Pending | None:
        """The open page for this code, or None if unknown, expired or already decided."""
        with self._lock:
            self._drop_expired()
            pending = self._pending.get(code)
            return pending if pending is not None and pending.outcome is None else None

    def _settle(self, code: str, digest: str, choice: str, text: str = "") -> tuple[str, str]:
        """Decide the page once. Returns (page title, sentence for the person)."""
        with self._lock:
            self._drop_expired()
            pending = self._pending.pop(code, None)
        no = "Not approved" if pending is None or pending.question.done_title == "Approved" else "Nothing changed"
        if pending is None or pending.outcome is not None:
            return no, "This page was already used or has expired. Nothing changed."
        if not secrets.compare_digest(digest, pending.digest):
            pending.outcome = "the page did not match the review"
            pending.done.set()
            return no, "This page does not match the current review. Nothing was approved."
        if choice == DECLINE:
            pending.outcome = "declined"
            pending.done.set()
            return no, "Nothing changed, and nothing was published. You can close this tab."
        try:
            said = pending.question.answer(choice, text)
        except Exception as err:  # a refusal from the chain, shown to the person in plain words
            if pending.question.field:  # a link typed wrong: the same page takes another one
                with self._lock:
                    self._pending[code] = pending
                return no, f"{no}: {err}. Go back to the question to answer again."
            pending.outcome = f"refused: {err}"
            pending.done.set()
            return no, f"{no}: {err}"
        pending.outcome = choice
        pending.done.set()
        return pending.question.done_title, said


def _security_headers(nonce: str) -> dict[str, str]:
    return {
        "Content-Security-Policy": (
            f"default-src 'none'; style-src 'nonce-{nonce}'; media-src 'self'; img-src 'self'; "
            "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
        ),
        "X-Frame-Options": "DENY",
        "X-Content-Type-Options": "nosniff",
        # Not `no-referrer`: with it a browser sends `Origin: null` on the page's own form, which is refused.
        # `same-origin` keeps the page's address from every other site just the same.
        "Referrer-Policy": "same-origin",
        "Cache-Control": "no-store",
        "Cross-Origin-Resource-Policy": "same-origin",
        "Cross-Origin-Opener-Policy": "same-origin",
    }


class _Handler(BaseHTTPRequestHandler):
    owner: ApprovalPages
    server_version = "video-chain"
    sys_version = ""

    def log_message(self, format: str, *args: object) -> None:
        return

    # -- routing

    def do_GET(self) -> None:
        if not self._host_ok():
            return
        parts = self.path.split("?", 1)[0].strip("/").split("/")
        if len(parts) >= 2 and parts[0] == "approve":
            pending = self.owner._take(parts[1])
            if pending is None:
                self._page(HTTPStatus.GONE, "This approval page has expired or was already used.", [])
                return
            if len(parts) == 2:
                self._review(parts[1], pending)
                return
            if len(parts) == 3 and parts[2] == "video":
                self._video(pending.video)
                return
        self._page(HTTPStatus.NOT_FOUND, "Nothing here.", [])

    def do_POST(self) -> None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 < length <= MAX_FORM:
            self.close_connection = True  # an unread body cannot be left for the next request
            self._page(HTTPStatus.BAD_REQUEST, "That request was not an approval.", [])
            return
        body = self.rfile.read(length)  # read before any refusal, so the browser gets the answer
        if not self._host_ok():
            return
        parts = self.path.split("?", 1)[0].strip("/").split("/")
        if len(parts) != 2 or parts[0] != "approve":
            self._page(HTTPStatus.NOT_FOUND, "Nothing here.", [])
            return
        if self.headers.get("Origin") != self.owner.origin:
            self._page(HTTPStatus.FORBIDDEN, "This approval must come from its own page.", [])
            return
        form = parse_qs(body.decode("utf-8", "replace"))
        decision = form.get("decision", [""])[0]
        digest = form.get("digest", [""])[0]
        text = form.get("text", [""])[0].strip()[:MAX_TEXT]
        pending = self.owner._take(parts[1])
        allowed = {value for value, _ in pending.question.choices} if pending is not None else {"approve", DECLINE}
        if decision not in allowed:
            self._page(HTTPStatus.BAD_REQUEST, "That request was not an approval.", [])
            return
        title, said = self.owner._settle(parts[1], digest, decision, text)
        self._page(HTTPStatus.OK, title, [said, "You can close this tab and go back to the chat."])

    def _host_ok(self) -> bool:
        if self.headers.get("Host") == self.owner.origin.removeprefix("http://"):
            return True
        self._page(HTTPStatus.MISDIRECTED_REQUEST, "Open this page from the address video-chain gave.", [])
        return False

    # -- responses

    def _send(self, status: HTTPStatus, body: bytes, content_type: str, nonce: str, extra: dict[str, str]) -> None:
        self.send_response(status)
        for name, value in {**_security_headers(nonce), **extra}.items():
            self.send_header(name, value)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _page(self, status: HTTPStatus, title: str, paragraphs: list[str], body: str = "") -> None:
        nonce = secrets.token_urlsafe(16)
        text = "".join(f"<p>{html.escape(p)}</p>" for p in paragraphs)
        content = f"<h1>{html.escape(title)}</h1>{text}{body}"
        document = _DOCUMENT.format(nonce=nonce, title=html.escape(title), body=content)
        self._send(status, document.encode("utf-8"), "text/html; charset=utf-8", nonce, {})

    def _review(self, code: str, pending: Pending) -> None:
        nonce = secrets.token_urlsafe(16)
        video = ""
        if pending.video.is_file():
            video = f'<video src="/approve/{html.escape(code)}/video" controls playsinline preload="metadata"></video>'
        facts = "\n".join(html.escape(line) for line in pending.lines)
        digest = html.escape(pending.digest)
        question = pending.question
        box = ""
        if question.field:
            box = (
                f"<label class=field>{html.escape(question.field)}"
                f'<input type="text" name="text" maxlength="{MAX_TEXT}" autocomplete="off"></label>'
            )
        buttons = "".join(
            f'<button name="decision" value="{html.escape(value)}" class={"yes" if i == 0 else "no"}>'
            f"{html.escape(label)}</button>"
            for i, (value, label) in enumerate(question.choices)
        )
        note = f"<p class=small>{html.escape(question.note)}</p>" if question.note else ""
        body = (
            f"<h1>{html.escape(question.title)}</h1>"
            f"<p class=lead>{html.escape(question.lead)}</p>"
            f"{video}<pre>{facts}</pre>"
            f'<form method="post" action="/approve/{html.escape(code)}">'
            f'<input type="hidden" name="digest" value="{digest}">{box}{buttons}'
            f"</form>{note}"
        )
        document = _DOCUMENT.format(nonce=nonce, title=html.escape(question.title), body=body)
        self._send(HTTPStatus.OK, document.encode("utf-8"), "text/html; charset=utf-8", nonce, {})

    def _video(self, path: Path) -> None:
        nonce = secrets.token_urlsafe(16)
        if not path.is_file():
            self._page(HTTPStatus.NOT_FOUND, "The video file is not there any more.", [])
            return
        size = path.stat().st_size
        start, end = 0, size - 1
        status = HTTPStatus.OK
        extra = {"Accept-Ranges": "bytes"}
        if match := _RANGE.match(self.headers.get("Range", "")):
            first, last = match.groups()
            if first:
                start, end = int(first), min(int(last), size - 1) if last else size - 1
            elif last:
                start = max(size - int(last), 0)
            if start > end or start >= size:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            status = HTTPStatus.PARTIAL_CONTENT
            extra["Content-Range"] = f"bytes {start}-{end}/{size}"
        length = end - start + 1
        self.send_response(status)
        for name, value in {**_security_headers(nonce), **extra}.items():
            self.send_header(name, value)
        self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(length))
        self.end_headers()
        with path.open("rb") as file:
            file.seek(start)
            left = length
            try:
                while left > 0 and (chunk := file.read(min(_CHUNK, left))):
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                return  # the browser stopped reading, as it does when seeking


_DOCUMENT = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="same-origin"><title>{title} · video-chain</title>
<style nonce="{nonce}">
:root {{ color-scheme: light dark; --ink: #17202a; --paper: #f6f7f9; --card: #ffffff; --line: #d9dde3;
  --go: #0b6e4f; --go-ink: #ffffff; --muted: #5b6573; }}
@media (prefers-color-scheme: dark) {{ :root {{ --ink: #e8ebef; --paper: #12161b; --card: #1b2128;
  --line: #2d3540; --go: #2fae7f; --go-ink: #06140e; --muted: #9aa4b1; }} }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--paper); color: var(--ink);
  font: 16px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }}
main {{ max-width: 720px; margin: 32px auto; padding: 28px; background: var(--card);
  border: 1px solid var(--line); border-radius: 14px; }}
h1 {{ margin: 0 0 8px; font-size: 26px; }}
.lead {{ margin: 0 0 20px; color: var(--muted); }}
video {{ display: block; max-width: 100%; max-height: 60vh; margin: 0 auto 20px; border-radius: 10px;
  background: #000; }}
pre {{ white-space: pre-wrap; word-break: break-word; background: var(--paper); border: 1px solid var(--line);
  border-radius: 10px; padding: 16px; font: 14px/1.5 ui-monospace, "Cascadia Mono", Menlo, monospace; }}
form {{ display: flex; gap: 12px; flex-wrap: wrap; margin: 20px 0 8px; }}
button {{ font: inherit; font-weight: 600; padding: 12px 20px; border-radius: 10px; cursor: pointer;
  border: 1px solid var(--line); background: var(--card); color: var(--ink); }}
button.yes {{ background: var(--go); border-color: var(--go); color: var(--go-ink); }}
button:focus-visible {{ outline: 3px solid var(--go); outline-offset: 2px; }}
.small {{ color: var(--muted); font-size: 14px; }}
label.field {{ display: flex; flex-direction: column; gap: 6px; width: 100%; font-weight: 600; }}
input[type=text] {{ font: inherit; padding: 10px 12px; border-radius: 10px; border: 1px solid var(--line);
  background: var(--paper); color: var(--ink); }}
</style></head>
<body><main>{body}</main></body></html>
"""
