"""The approval page: the person approves a video's posts in their own browser, with the video in front of them.
One page asks about every network the video goes to, and each can be left out.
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
- An old page approving a changed post: the page carries the approval digest of each post it shows, and the
  approval of one is refused if it changed since.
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
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from .screen import Screen

EXPIRES_AFTER = 15 * 60  # seconds an unanswered page stays valid
MAX_FORM = 2048  # bytes: the form holds a choice, one digest per network and at most one short line of text
MAX_TEXT = 300
_CHUNK = 1 << 16
_RANGE = re.compile(r"bytes=(\d*)-(\d*)$")

Decide = Callable[[int, str], str]
"""Approve target N for digest D, and return a sentence for the person. Raises on a refusal."""

AGAIN = "To see the post again, go back to the chat and ask for a new approval page."
DECLINE = "decline"  # the choice every question has: change nothing


@dataclass(frozen=True)
class Post:
    """One target as its page shows it."""

    target: int
    screen: Screen


@dataclass(frozen=True)
class Question:
    """One question for the person. `answer(choice, text)` acts on any choice but DECLINE and returns a
    sentence for them; it raises on a refusal. Without it the question is an approval: the yes is given post by
    post, and the page says all that it covers."""

    title: str
    lead: str
    choices: tuple[tuple[str, str], ...]  # (value, button label); the first is the main one
    answer: Callable[[str, str], str] | None = None
    done_title: str = "Done"
    field: str | None = None  # the label of an optional one-line text box
    note: str = ""

    @property
    def approval(self) -> bool:
        return self.answer is None


@dataclass
class Pending:
    posts: tuple[Post, ...]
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

    def open(self, posts: Sequence[Post], video: Path) -> str:
        """Register an approval page for exactly these posts of one video and return its address. Any earlier
        page about one of them is withdrawn, so only the newest review can be approved."""
        codes = ", ".join(post.screen.digest[:12] for post in posts)
        now = any(not post.screen.scheduled for post in posts)
        question = Question(
            title=f"Post this on {_names([post.screen.network for post in posts])}?",
            lead="This is exactly what goes out. Nothing is posted until you approve it here, and if anything "
            "changes after that, you are asked again."
            + (" Untick a network to leave it out." if len(posts) > 1 else ""),
            choices=(("approve", "Approve and post" if now else "Approve"), (DECLINE, "Not now")),
            done_title="Approved",
            note=f"This page works for {EXPIRES_AFTER // 60} minutes. Approval code {codes}.",
        )
        return self._register(tuple(posts), video, question)

    def ask(self, target: int, screen: Screen, video: Path, question: Question) -> str:
        """Register a page that asks the person `question` about a target, and return its address."""
        return self._register((Post(target, screen),), video, question)

    def _register(self, posts: tuple[Post, ...], video: Path, question: Question) -> str:
        self._start()
        code = secrets.token_urlsafe(32)
        targets = {post.target for post in posts}
        with self._lock:
            self._drop_expired()
            for old, pending in list(self._pending.items()):
                if pending.outcome is None and targets & {post.target for post in pending.posts}:
                    pending.outcome = "replaced by a newer page"
                    pending.done.set()
                    del self._pending[old]
            self._pending[code] = Pending(posts, video, self._clock() + EXPIRES_AFTER, question)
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

    def _settle(self, code: str, digests: list[str], choice: str, text: str = "") -> tuple[str, list[str]]:
        """Decide the page once, about the posts with these digests. Returns (page title, sentences for the
        person)."""
        with self._lock:
            self._drop_expired()
            pending = self._pending.pop(code, None)
        no = "Not approved" if pending is None or pending.question.approval else "Nothing changed"
        if pending is None or pending.outcome is not None:
            return no, [f"This page was already used or has expired. Nothing changed. {AGAIN}"]
        if choice == DECLINE:
            pending.outcome = "declined"
            pending.done.set()
            return no, ["Nothing changed, and nothing was published."]
        chosen = [post for post in pending.posts if post.screen.digest in digests]
        if not digests and len(pending.posts) > 1:  # every network unticked: the same page asks again
            with self._lock:
                self._pending[code] = pending
            return no, ["No network was ticked. Go back and tick at least one, or press Not now."]
        if not chosen or len(chosen) != len(set(digests)):
            pending.outcome = "the page did not match the review"
            pending.done.set()
            return no, ["This page does not match the current review. Nothing was approved."]
        if pending.question.answer is None:
            return self._approve(pending, chosen)
        try:
            said = pending.question.answer(choice, text)
        except Exception as err:  # a refusal from the chain, shown to the person in plain words
            if pending.question.field:  # a link typed wrong: the same page takes another one
                with self._lock:
                    self._pending[code] = pending
                return no, [f"{no}: {err}. Go back to the question to answer again."]
            pending.outcome = f"refused: {err}"
            pending.done.set()
            return no, [f"{no}: {err}"]
        pending.outcome = choice
        pending.done.set()
        return pending.question.done_title, [said]

    def _approve(self, pending: Pending, chosen: list[Post]) -> tuple[str, list[str]]:
        """Approve each post on its own: one that is refused does not stop the others."""
        said, approved = [], 0
        for post in pending.posts:
            name = f"{post.screen.network}: " if len(pending.posts) > 1 else ""
            if post not in chosen:
                said.append(f"{name}left out. Nothing was approved there.")
                continue
            try:
                said.append(name + self._decide(post.target, post.screen.digest))
                approved += 1
            except Exception as err:  # a refusal from the chain, shown to the person in plain words
                said.append(f"{name}Not approved: {err}")
        pending.outcome = "approve" if approved else f"refused: {'; '.join(said)}"
        pending.done.set()
        return pending.question.done_title if approved else "Not approved", said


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
                self._page(HTTPStatus.GONE, "This page has expired or was already used", [AGAIN])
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
        text = form.get("text", [""])[0].strip()[:MAX_TEXT]
        pending = self.owner._take(parts[1])
        allowed = {value for value, _ in pending.question.choices} if pending is not None else {"approve", DECLINE}
        if decision not in allowed:
            self._page(HTTPStatus.BAD_REQUEST, "That request was not an approval.", [])
            return
        title, said = self.owner._settle(parts[1], form.get("digest", []), decision, text)
        self._page(HTTPStatus.OK, title, [*said, "You can close this tab and go back to the chat."])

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
        text = "".join(f"<p>{_e(p)}</p>" for p in paragraphs)
        content = f"<main><h1>{_e(title)}</h1>{text}{body}</main>"
        document = _DOCUMENT.format(nonce=nonce, title=_e(title), body=content)
        self._send(status, document.encode("utf-8"), "text/html; charset=utf-8", nonce, {})

    def _review(self, code: str, pending: Pending) -> None:
        nonce = secrets.token_urlsafe(16)
        question, posts = pending.question, pending.posts
        video = ""
        if pending.video.is_file():
            video = (
                f'<div class=watch><video src="/approve/{_e(code)}/video" controls playsinline preload="metadata">'
                f"</video><p class=small>If it does not play here, open this file: {_e(posts[0].screen.file)}</p></div>"
            )
        box = ""
        if question.field:
            box = (
                f"<label class=field>{_e(question.field)}"
                f'<input type="text" name="text" maxlength="{MAX_TEXT}" autocomplete="off"></label>'
            )
        buttons = "".join(
            f'<button name="decision" value="{_e(value)}" class={"yes" if i == 0 else "no"}>{_e(label)}</button>'
            for i, (value, label) in enumerate(question.choices)
        )
        note = f"<p class=small>{_e(question.note)}</p>" if question.note else ""
        if len(posts) == 1:
            facts = _facts(posts[0].screen, question.approval, "h2")
            facts += f'<input type="hidden" name="digest" value="{_e(posts[0].screen.digest)}">'
        else:
            public = [post.screen.network for post in posts if post.screen.public]  # said before any scrolling
            # Enter on a box presses the form's first button. This one closes a dialog, and there is none, so
            # Enter does nothing (a disabled button is skipped, and the next one approves).
            facts = '<button formmethod="dialog" hidden></button>'
            facts += f"<p class=open><span>Everyone can see it on {_e(_names(public))}</span></p>" if public else ""
            facts += "".join(
                f'<section><h2><label><input type="checkbox" name="digest" value="{_e(post.screen.digest)}" checked>'
                f"{_e(post.screen.network)}</label></h2>{_facts(post.screen, question.approval, 'h3')}</section>"
                for post in posts
            )
        body = (
            f"<main{' class=review' if video else ''}>{video}<div>"
            f'<form method="post" action="/approve/{_e(code)}">'
            f"<h1>{_e(question.title)}</h1><p class=lead>{_e(question.lead)}</p>{facts}"
            f"<div class=answer>{box}{buttons}</div></form>{note}</div></main>"
        )
        document = _DOCUMENT.format(nonce=nonce, title=_e(question.title), body=body)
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
            except ConnectionError:
                return  # the browser stopped reading, as it does when seeking


_DOCUMENT = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="same-origin"><title>{title} - video-chain</title>
<style nonce="{nonce}">
:root {{ color-scheme: light dark; --ink: #14211b; --paper: #f7f9f8; --muted: #52635a; --line: #cfdad4;
  --go: #0b6e4f; --go-ink: #ffffff; --open: #fff0cf; --open-ink: #5a3a00; }}
@media (prefers-color-scheme: dark) {{ :root {{ --ink: #e9f0ec; --paper: #111815; --muted: #a0b2a8;
  --line: #2f3c36; --go: #4cc596; --go-ink: #05140d; --open: #4a3510; --open-ink: #ffe2a6; }} }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--paper); color: var(--ink); overflow-wrap: break-word;
  font: 17px/1.5 "Segoe UI Variable Text", "Segoe UI", system-ui, -apple-system, Roboto, sans-serif; }}
main {{ max-width: 620px; margin: 0 auto; padding: 48px 24px 0; }}
main.review {{ max-width: 1040px; display: grid; grid-template-columns: minmax(0, 340px) minmax(0, 1fr);
  gap: 24px 56px; align-items: start; }}
.watch {{ position: sticky; top: 24px; }}
video {{ display: block; width: 100%; max-height: calc(100vh - 130px); border-radius: 6px; background: #000; }}
h1 {{ margin: 0 0 12px; font: 600 38px/1.12 "Segoe UI Variable Display", "Segoe UI", system-ui, -apple-system,
  Roboto, sans-serif; letter-spacing: -0.02em; text-wrap: balance; }}
h2, h3 {{ margin: 36px 0 8px; font-size: 17px; font-weight: 600; }}
section {{ margin-top: 36px; padding-top: 24px; border-top: 1px solid var(--line); }}
section h2 {{ margin: 0; font-size: 24px; }}
section h3 {{ margin-top: 24px; }}
section dl {{ margin-top: 12px; gap: 4px 24px; }}
section label {{ display: flex; align-items: center; gap: 12px; min-height: 44px; cursor: pointer; }}
input[type=checkbox] {{ width: 24px; height: 24px; margin: 0; accent-color: var(--go); }}
p {{ margin: 0 0 12px; }}
.lead {{ color: var(--muted); max-width: 60ch; }}
dl {{ display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 10px 24px; margin: 24px 0 0; }}
dt {{ color: var(--muted); }}
dd {{ margin: 0; font-weight: 600; }}
.open span {{ background: var(--open); color: var(--open-ink); padding: 3px 8px;
  border-radius: 4px; box-decoration-break: clone; -webkit-box-decoration-break: clone; }}
.post {{ border-left: 3px solid var(--line); padding-left: 18px; max-width: 65ch; }}
.post .title {{ font-size: 20px; line-height: 1.3; font-weight: 600; }}
.post .text {{ white-space: pre-wrap; }}
ul {{ margin: 0 0 12px; padding-left: 20px; }}
details {{ margin-top: 24px; color: var(--muted); font-size: 15px; }}
summary {{ cursor: pointer; }}
details ul {{ margin-top: 8px; }}
.answer {{ position: sticky; bottom: 0; display: flex; gap: 12px; flex-wrap: wrap; margin: 32px 0 0; padding: 16px 0;
  background: var(--paper); border-top: 1px solid var(--line); }}
button {{ font: inherit; font-weight: 600; min-height: 48px; padding: 10px 24px; border-radius: 6px;
  cursor: pointer; border: 1px solid var(--muted); background: transparent; color: var(--ink); }}
button.yes {{ background: var(--go); border-color: var(--go); color: var(--go-ink); padding: 10px 36px; }}
button:focus-visible, summary:focus-visible, input:focus-visible {{ outline: 3px solid var(--go);
  outline-offset: 2px; }}
.small {{ color: var(--muted); font-size: 14px; margin: 10px 0 24px; }}
label.field {{ display: flex; flex-direction: column; gap: 6px; width: 100%; font-weight: 600; }}
input[type=text] {{ font: inherit; min-height: 48px; padding: 10px 12px; border-radius: 6px;
  border: 1px solid var(--muted); background: transparent; color: var(--ink); }}
.open {{ font-weight: 600; }}
@media (max-width: 760px) {{
  main, main.review {{ display: block; padding: 24px 18px 0; }}
  .watch {{ position: static; margin-bottom: 24px; }}
  video {{ max-height: 42vh; }}
  h1 {{ font-size: 30px; }}
  dl {{ grid-template-columns: minmax(0, 1fr); gap: 0; }}
  dd {{ margin-bottom: 12px; }}
  button {{ flex: 1; }}
}}
</style></head>
<body>{body}</body></html>
"""


def _e(value: object) -> str:
    return html.escape(str(value))


def _list(items: Iterable[str]) -> str:
    return "<ul>" + "".join(f"<li>{_e(item)}</li>" for item in items) + "</ul>"


def _names(networks: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(networks[:-1]), networks[-1]]))


def _facts(screen: Screen, approval: bool, heading: str) -> str:
    """Where it goes and who sees it, then the post as it will read, then what it declares. A question about
    a post already approved needs only enough to recognise it."""
    rows = [("Account", screen.account, ""), ("Who can see it", screen.who, " class=open" if screen.public else "")]
    if approval:
        rows += [("When", screen.when, ""), ("Sound", screen.sound, "")]
    if approval and screen.options != "none":
        rows.append(("Settings", screen.options, ""))
    facts = "".join(f"<dt>{name}</dt><dd{mark}><span>{_e(value)}</span></dd>" for name, value, mark in rows)
    title = f"<p class=title>{_e(screen.title)}</p>" if screen.title else ""
    text = f"<p class=text>{_e(screen.text)}</p>" if screen.text else "<p class=text>(no text)</p>"
    tags = f"<p>Tags: {_e(', '.join(screen.tags))}</p>" if screen.tags else ""
    unsent = f"<p class=small>Not sent: {_e(screen.unsent)}.</p>" if approval and screen.unsent else ""
    declares = ""
    if approval and screen.declares:
        declares = (
            f"<{heading}>What you tell {_e(screen.network)} about it</{heading}>{_list(screen.declares)}"
            "<p class=small>If any of this is wrong, press Not now and say so in the chat.</p>"
        )
    notes = ""
    if approval and screen.notes:
        notes = f"<details><summary>Good to know about {_e(screen.network)}</summary>{_list(screen.notes)}</details>"
    post = f"<{heading}>The post</{heading}>"
    return f"<dl>{facts}</dl>{post}<div class=post>{title}{text}{tags}</div>{unsent}{declares}{notes}"
