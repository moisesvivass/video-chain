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
- Replays: each page decides once. After a yes it only shows how the posts are doing; an unanswered page expires.
- A click meant for something else: the page opens by itself, so it takes no yes in its first second.
- Framing, scripts and referrers: no JavaScript (the phone's switch between networks is radio buttons and
  style, outside the form), a strict Content-Security-Policy, no framing, and no
  referrer to any other site.
"""

from __future__ import annotations

import mimetypes
import re
import secrets
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs

from ..domain.models import Label
from ..services.context import HasProblems
from .page_look import document, icon, network_mark
from .page_look import esc as _e
from .phone import phone_stage
from .screen import Screen

EXPIRES_AFTER = 60 * 60  # seconds an unanswered page stays valid: people come back to it later
LOOK_FIRST = 1.0
"""Seconds a page has to be open before it takes a yes. It opens by itself, in front of whatever the person was
doing, so a click meant for something else could land on the button."""
MAX_FORM = 2048  # bytes: the form holds a choice, one digest per network and at most one short line of text
MAX_TEXT = 300
_CHUNK = 1 << 16
_RANGE = re.compile(r"bytes=(\d*)-(\d*)$")

Decide = Callable[[int, str], str]
"""Approve target N for digest D, and return a sentence for the person. Raises on a refusal."""


@dataclass(frozen=True)
class Progress:
    """How a post the person approved is doing. `later` is one that waits for its time."""

    state: Literal["working", "done", "later", "trouble", "skipped"]
    said: str
    link: str = ""
    paste: str = ""  # text the person pastes into the network's app themselves, for a draft sent there
    details: str = ""  # the network's own words about a trouble, folded away under the plain sentence


DECIDING = "deciding"  # the outcome while a yes is being given: a second press waits for it
AGAIN = "Go back to the chat and ask to see it again."
CHANGED = "It cannot go out as it is now. Ask in the chat to fix it and show it again."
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
    shown_at: float | None = None  # when the person's browser first got the page
    ended: dict[int, Progress] = field(default_factory=dict)  # by target, once the person approved
    outcome: str | None = None  # the choice made, "declined", or the refusal shown to the person
    done: threading.Event = field(default_factory=threading.Event)


class ApprovalPages:
    """Serves approval pages on 127.0.0.1 from a background thread, started on the first page."""

    def __init__(
        self,
        decide: Decide,
        clock: Callable[[], float] = time.monotonic,
        progress: Callable[[int], Progress] | None = None,
    ) -> None:
        """`progress` tells how an approved target is doing: with it, the page the person approved on goes on to
        show each post until it is out, with its link."""
        self._decide = decide
        self._progress = progress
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
        later = [post.screen.scheduled for post in posts]
        button = "Schedule" if all(later) else "Post and schedule" if any(later) else "Post now"
        question = Question(
            title=f"Ready to post on {names([post.screen.network for post in posts])}?",
            lead="This is how your post will look. Nothing goes out until you press the button."
            + (" Switch off any place you want to skip." if len(posts) > 1 else ""),
            choices=(("approve", button), (DECLINE, "Not now")),
            done_title="All set",
            note="Want to change something? Press Not now and say it in the chat. This page closes in "
            "an hour; you can always ask for it again.",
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

    def _too_soon(self, pending: Pending) -> bool:
        """Whether nobody can have read the page yet. One that was never shown cannot be answered either."""
        return LOOK_FIRST > 0 and (pending.shown_at is None or self._clock() - pending.shown_at < LOOK_FIRST)

    def _ends(self, code: str) -> Pending | None:
        """The page for this code if the person approved on it: from then on it only shows how the posts do. A
        second press, or a reload, waits here for the first to be decided."""
        with self._lock:
            self._drop_expired()
            pending = self._pending.get(code)
        if pending is not None and pending.outcome == DECIDING:
            pending.done.wait()
        return pending if pending is not None and pending.ended else None

    def _follow(self, pending: Pending) -> list[tuple[Post, Progress]]:
        """Each post with how it is doing now. One that ended, was left out or was refused is not asked again."""
        for post in pending.posts:
            if self._progress is not None and pending.ended[post.target].state == "working":
                try:
                    pending.ended[post.target] = self._progress(post.target)
                except Exception:  # busy for a moment, for one: it stays as it was and the page asks again
                    break
        if any(end.state == "working" for end in pending.ended.values()):
            pending.expires = self._clock() + EXPIRES_AFTER  # a long upload never outlives its page
        return [(post, pending.ended[post.target]) for post in pending.posts]

    def _settle(self, code: str, digests: list[str], choice: str, text: str = "") -> tuple[str, list[str]]:
        """Decide the page once, about the posts with these digests. Returns (page title, sentences for the
        person)."""
        with self._lock:
            self._drop_expired()
            pending = self._pending.get(code)
            taken = pending is None or pending.outcome is not None
            if pending is not None and not taken:
                del self._pending[code]
                chosen = [post for post in pending.posts if post.screen.digest in digests]
                if choice != DECLINE and pending.question.approval and chosen and len(chosen) == len(set(digests)):
                    pending.outcome = DECIDING
                    self._pending[code] = pending  # it cannot be answered again, only looked at
        no = "Nothing was posted" if pending is None or pending.question.approval else "Nothing changed"
        if pending is None or taken:
            return no, [f"This page was already used or has closed. {AGAIN}"]
        if choice == DECLINE:
            pending.outcome = "declined"
            pending.done.set()
            return no, ["Go back to the chat and say what you want to change."]
        if not digests and len(pending.posts) > 1:  # every network unticked: the same page asks again
            with self._lock:
                self._pending[code] = pending
            return no, ["You did not pick a place to post. Go back and switch on at least one."]
        if not chosen or len(chosen) != len(set(digests)):
            pending.outcome = "the page did not match the review"
            pending.done.set()
            return no, [f"This page does not match your latest version. {AGAIN}"]
        if pending.question.answer is None:
            self._approve(pending, chosen)
            return "", []  # the page that follows the posts says the rest
        try:
            said = pending.question.answer(choice, text)
        except Exception as err:  # a refusal from the chain, shown to the person in plain words
            if pending.question.field:  # a link typed wrong: the same page takes another one
                with self._lock:
                    self._pending[code] = pending
                return no, [f"{sentence(err)} Go back to try again."]
            pending.outcome = f"refused: {err}"
            pending.done.set()
            return no, [sentence(err)]
        pending.outcome = choice
        pending.done.set()
        return pending.question.done_title, [said]

    def _approve(self, pending: Pending, chosen: list[Post]) -> None:
        """Approve each post on its own: one that is refused does not stop the others."""
        approved, ended = 0, {}
        for post in pending.posts:
            if post not in chosen:
                ended[post.target] = Progress("skipped", "Skipped.")
                continue
            try:
                said = self._decide(post.target, post.screen.digest)
                ended[post.target] = Progress("working" if self._progress else "done", f"{said[:1].upper()}{said[1:]}")
                approved += 1
            except HasProblems as err:  # it broke a rule since the page opened (its time passed, say): the rule's
                # own words are for the chat
                ended[post.target] = Progress("trouble", f"Not posted. {CHANGED}", details=sentence(err))
            except Exception as err:  # a refusal from the chain, shown to the person in plain words
                ended[post.target] = Progress("trouble", f"Not posted. {sentence(err)}")
        refused = "; ".join(f"{p.screen.network}: {_told(ended[p.target])}" for p in pending.posts)
        pending.ended = ended
        pending.outcome = "approve" if approved else f"refused: {refused}"
        pending.expires = self._clock() + EXPIRES_AFTER
        pending.done.set()


def security_headers(nonce: str) -> dict[str, str]:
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
                if len(parts) == 2 and (ended := self.owner._ends(parts[1])) is not None:
                    self._ending(parts[1], ended)
                    return
                self._page(HTTPStatus.GONE, "This page was already used or has closed", [AGAIN])
                return
            if len(parts) == 2:
                self._review(parts[1], pending)
                return
            if len(parts) == 3 and parts[2] == "video":
                send_video(self, pending.video, self._gone)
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
        if pending is not None and decision != DECLINE and self.owner._too_soon(pending):
            self._review(parts[1], pending)  # the same page, still waiting for an answer
            return
        title, said = self.owner._settle(parts[1], form.get("digest", []), decision, text)
        if (ended := self.owner._ends(parts[1])) is not None:  # a second press shows the same, and posts nothing
            self._ending(parts[1], ended)
            return
        self._page(HTTPStatus.OK, title, [*said, "You can close this tab."])

    def _host_ok(self) -> bool:
        if self.headers.get("Host") == self.owner.origin.removeprefix("http://"):
            return True
        self._page(HTTPStatus.MISDIRECTED_REQUEST, "Open this page from the address video-chain gave.", [])
        return False

    # -- responses

    def _send(self, status: HTTPStatus, body: bytes, content_type: str, nonce: str, extra: dict[str, str]) -> None:
        self.send_response(status)
        for name, value in {**security_headers(nonce), **extra}.items():
            self.send_header(name, value)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _page(self, status: HTTPStatus, title: str, paragraphs: list[str]) -> None:
        text = "".join(f"<p class=lead>{_e(p)}</p>" for p in paragraphs)
        self._html(status, title, f"<main><h1>{_e(title)}</h1>{text}</main>")

    def _html(self, status: HTTPStatus, title: str, body: str, refresh: str = "") -> None:
        nonce = secrets.token_urlsafe(16)
        page = document(nonce, title, body, refresh=refresh)
        self._send(status, page.encode("utf-8"), "text/html; charset=utf-8", nonce, {})

    def _ending(self, code: str, pending: Pending) -> None:
        """What became of each post. The page loads itself again while one is on its way."""
        ends = self.owner._follow(pending)
        states = {end.state for _, end in ends}
        working = "working" in states
        if working:
            title, lead = "Posting your video", "You can close this tab, but keep your chat app open until it is out."
        elif states <= {"trouble", "skipped"}:
            title, lead = "Nothing was posted", "Go back to the chat and say what happened."
        elif "trouble" in states:
            title, lead = "Almost everything is out", "Go back to the chat to sort out the rest."
        else:
            title, lead = pending.question.done_title, "You can close this tab."
        rows = "".join(_end(post.screen, end) for post, end in ends)
        body = f"<main><h1>{_e(title)}</h1><p class=lead>{_e(lead)}</p><ul class=ends>{rows}</ul></main>"
        self._html(HTTPStatus.OK, title, body, refresh=f"/approve/{code}" if working else "")

    def _gone(self) -> None:
        self._page(HTTPStatus.NOT_FOUND, "The video file is not there any more.", [])

    def _review(self, code: str, pending: Pending) -> None:
        question, posts = pending.question, pending.posts
        if pending.shown_at is None:
            pending.shown_at = self.owner._clock()
        stage = ""
        source = f"/approve/{_e(code)}/video" if pending.video.is_file() else None
        if question.approval:  # the post as it will look on each network, in a phone
            stage = phone_stage([post.screen for post in posts], source)
        elif source is not None:
            stage = (
                f'<div class=stage><video class=glow src="{source}#t=0.5" muted playsinline preload="metadata" '
                f'tabindex="-1" aria-hidden="true"></video>'
                f'<video class=film src="{source}" controls playsinline preload="metadata"></video></div>'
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
        # Enter on a switch presses the form's first button. This one closes a dialog, and there is none, so
        # Enter does nothing (a disabled button is skipped, and the next one approves).
        places = '<button formmethod="dialog" hidden></button>' if len(posts) > 1 else ""
        places += "".join(place(post.screen, question.approval, choose=len(posts) > 1) for post in posts)
        public = [post.screen.network for post in posts if post.screen.public] if question.approval else []
        seen = ""  # next to the button, so nobody presses it without having read this
        if public:
            seen = f"<p class=seen>{icon('everyone')}Everyone will be able to see it on {_e(names(public))}</p>"
        body = (
            f"<main{' class=review' if stage else ''}>{stage}<div class=side>"
            f'<form method="post" action="/approve/{_e(code)}">'
            f"<h1>{_e(question.title)}</h1><p class=lead>{_e(question.lead)}</p>{places}"
            f"<div class=answer>{seen}{box}{buttons}</div></form>{note}</div></main>"
        )
        self._html(HTTPStatus.OK, question.title, body)


def send_video(handler: BaseHTTPRequestHandler, path: Path, not_there: Callable[[], None]) -> None:
    """Stream a video file, with byte ranges, so a browser can seek. `not_there` answers when it is gone."""
    nonce = secrets.token_urlsafe(16)
    if not path.is_file():
        not_there()
        return
    size = path.stat().st_size
    start, end = 0, size - 1
    status = HTTPStatus.OK
    extra = {"Accept-Ranges": "bytes"}
    if match := _RANGE.match(handler.headers.get("Range", "")):
        first, last = match.groups()
        if first:
            start, end = int(first), min(int(last), size - 1) if last else size - 1
        elif last:
            start = max(size - int(last), 0)
        if start > end or start >= size:
            handler.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
            handler.send_header("Content-Range", f"bytes */{size}")
            handler.end_headers()
            return
        status = HTTPStatus.PARTIAL_CONTENT
        extra["Content-Range"] = f"bytes {start}-{end}/{size}"
    length = end - start + 1
    handler.send_response(status)
    for name, value in {**security_headers(nonce), **extra}.items():
        handler.send_header(name, value)
    handler.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
    handler.send_header("Content-Length", str(length))
    handler.end_headers()
    with path.open("rb") as file:
        file.seek(start)
        left = length
        try:
            while left > 0 and (chunk := file.read(min(_CHUNK, left))):
                handler.wfile.write(chunk)
                left -= len(chunk)
        except ConnectionError:
            return  # the browser stopped reading, as it does when seeking


_LINK = re.compile(r" \((https://[^\s()]+)\)")
# Only the networks' own terms pages become links: a declaration can repeat an option an agent set (a board id,
# say), and a link on this page must never lead anywhere an agent chose.
TERMS_PAGES = ("https://www.tiktok.com/legal/",)


def _linked(said: str) -> str:
    """A declaration, escaped, with each of a network's terms pages it names in brackets made a link, so the person
    can read what they agree to. Any other address stays text."""
    out, at = [], 0
    for found in _LINK.finditer(said):
        if not found[1].startswith(TERMS_PAGES):
            continue
        out.append(_e(said[at : found.start()]))
        out.append(f' (<a href="{_e(found[1])}" target="_blank" rel="noopener noreferrer">read it</a>)')
        at = found.end()
    return "".join(out) + _e(said[at:])


def _declared(said: str) -> str:
    """One declaration; a label the network prints on the post stands out, like a post everyone can see. One span
    holds the line, so a list laid out in rows keeps its words and links together."""
    return f"<li><span{' class=shown' if isinstance(said, Label) else ''}>{_linked(said)}</span></li>"


def _told(end: Progress) -> str:
    """One network's ending, for the agent that waits on the page: the plain sentence and the words behind it."""
    return f"{end.said} ({end.details})" if end.details else end.said


def sentence(err: Exception) -> str:
    """A refusal, written for the terminal in lower case with no full stop, as a sentence."""
    said = str(err).rstrip(".")
    return f"{said[:1].upper()}{said[1:]}."


def names(networks: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(networks[:-1]), networks[-1]]))


def place(screen: Screen, approval: bool, *, choose: bool) -> str:
    """One network: where the post goes and who sees it, then the post as it will read, then its other settings.
    Only what differs from a plain post is named. A question about a post already approved needs only enough to
    recognise it. `choose` gives it a switch, to leave it out."""
    keep = ""  # what a scheduled post needs from the person until then
    facts = [f"<li{' class=open' if screen.public else ''}>{icon(screen.seen_icon)}{_e(screen.seen_words)}</li>"]
    if approval:
        at, _, keep = screen.when.partition(". ")
        facts.append(f"<li>{icon('time')}{_e(at)}</li>")
        facts += [f"<li>{icon('muted')}Sound removed</li>"] if screen.muted else []
    title = f"<p class=title>{_e(screen.title)}</p>" if screen.title else ""
    text = f"<p class=text>{_e(screen.text)}</p>" if screen.text else "<p class=text>(no text)</p>"
    tags = f"<p class=small>Tags: {_e(', '.join(screen.tags))}</p>" if screen.tags else ""
    also = "".join(_declared(said) for said in screen.declares) if approval else ""
    digest = f'name="digest" value="{_e(screen.digest)}"'
    name = f"{network_mark(screen.network)}<span class=name>"
    network = f"<strong class=network>{_e(screen.network)}</strong>"
    account = f"<span class=small>{_e(screen.account)}</span></span>"
    if choose:
        head = (
            f"<label class=head>{name}{network}{account}"
            f'<input type="checkbox" {digest} aria-label="{_e(screen.network)}" checked></label>'
        )
    else:
        head = f'<div class=head>{name}{network}{account}</div><input type="hidden" {digest}>'
    return (
        f'<section class=place aria-label="{_e(screen.network)}">{head}'
        f"<div class=rest><ul class=facts>{''.join(facts)}</ul>{f'<p class=keep>{_e(keep)}.</p>' if keep else ''}"
        f"<div class=post>{title}{text}{tags}</div>"
        f"{f'<p class=label>Declared with the post</p><ul class=also>{also}</ul>' if also else ''}</div></section>"
    )


def _end(screen: Screen, end: Progress) -> str:
    """One network's line on the page that follows the posts. Only a web address becomes a link."""
    sign = "" if end.state == "working" else icon("time" if end.state == "later" else end.state)
    link = ""
    if end.link.startswith("https://"):
        link = f'<a class=go href="{_e(end.link)}" target="_blank" rel="noopener noreferrer">See it</a>'
    # No script copies it (the page runs none): one tap selects the whole text, ready to copy.
    paste = f"<p class=paste>{_e(end.paste)}</p>" if end.paste else ""
    # The plain sentence says what to do; the network's own words, codes and addresses included, stay folded
    # away as text for whoever helps (a <details> opens with no script).
    details = f"<details><summary>Details</summary><p>{_e(end.details)}</p></details>" if end.details else ""
    return (
        f"<li>{network_mark(screen.network)}<div class=name><strong class=network>{_e(screen.network)}</strong>"
        f"<p>{_e(end.said)}</p>{paste}{details}</div>"
        f"{link}<span class='sign {end.state}'>{sign}</span></li>"
    )
