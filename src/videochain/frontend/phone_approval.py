"""Approving from a phone (decision 0007). When an agent working on its own says a post is ready, the person opens
one fixed page on their phone, sees what waits for them with the same review as the computer's page, and
approves the exact post there.

One server, two sides, told apart by the `Host` a request names:

- **The computer's side**, at http://127.0.0.1:PORT, for the person at the computer: it pairs a phone (a QR code,
  good for five minutes and one use) and lists the paired phones, each with a Remove button.
- **The phone's side**, at the name the person's private network gives this computer (Tailscale Serve:
  https://NAME.TAILNET.ts.net, which forwards to 127.0.0.1:PORT). It works only with a paired phone's key, kept
  in a cookie no script can read. Without that key it shows nothing and approves nothing, so an address that
  leaks (in a chat, a notification, an agent's log) opens nothing.

What each side guards against:
- An agent key: worthless here. This port is not the agents' port, and only a phone key opens the phone's side.
- The open internet: the phone's side refuses a request that did not come through Tailscale Serve (Serve adds
  `Tailscale-User-Login` and strips it from what a device sends; Funnel, which is public, never adds it). The
  computer's side refuses any request that came through a proxy at all.
- Another website: forms are accepted only from the page's own origin, and the cookie is `SameSite=Strict`.
- DNS rebinding: a request must name this side's own host.
- A changed post: each approval carries the digest of what the phone showed, and a changed post is refused.
- Replays: an approved post is approved; a second press changes nothing.
- Framing, scripts and referrers: no JavaScript, a strict Content-Security-Policy, no framing.
Not stopped: a program already running on the computer as the person, which could pair itself. It could already
type in the terminal or click the local page (SECURITY.md); the list of paired phones makes it visible.
"""

from __future__ import annotations

import html
import re
import secrets
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import groupby
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit
from zoneinfo import ZoneInfo

import segno

from ..config.settings import Settings, load
from ..domain.digest import approval_digest
from ..domain.states import State
from ..services.agenda import agenda
from ..services.approve import approve
from ..services.context import Context
from ..store.devices import Device, DeviceRepo, PairingRefused
from .approval_page import MAX_FORM, Post, names, place, security_headers, send_video, sentence
from .known import KNOWN
from .page_look import document
from .screen import NETWORKS, review_screen
from .wiring import chain_for

COOKIE = "__Host-videochain-phone"  # `__Host-`: the browser keeps it to this exact host, secure, path /
COOKIE_LASTS = 365 * 24 * 60 * 60  # seconds: a phone is paired until the person removes it
TAILSCALE_USER = "Tailscale-User-Login"
PROXIED = ("Tailscale-User-Login", "Tailscale-User-Name", "X-Forwarded-For", "X-Forwarded-Host", "Forwarded")
LOCAL_TEST_HOST = "localhost"  # the phone's side on this computer only, for trying it without Tailscale
SERVING = threading.Event()  # set while this process serves the phone's page, so the agenda can point to it
_HOST = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$")


def phone_host(given: str) -> str:
    """The bare name the phone uses, from what the person typed: a copied address loses its `https://` and
    its slash. Anything else that is not a host name is refused."""
    host = given.strip().lower().removeprefix("https://").removeprefix("http://").rstrip("/")
    if not _HOST.match(host):
        raise ValueError(f"--phone-host wants this computer's name only, like my-pc.tail1234.ts.net, not {given!r}")
    return host


Sent = Callable[[int], None]
"""Start sending an approved target, as the approval page does: the person's yes is the only one needed."""


@dataclass(frozen=True)
class Waiting:
    """One video whose posts wait for the person's yes."""

    post_id: int
    video: Path
    posts: tuple[Post, ...]
    blocked: tuple[str, ...]  # networks whose post has a problem to fix in the chat first


class PhonePages:
    """Serves both sides on 127.0.0.1:`port` from a background thread."""

    def __init__(self, home: Path, phone_host: str, port: int, sent: Sent) -> None:
        """`phone_host` is the name the phone uses, like `my-pc.tail1234.ts.net`, or `localhost` to try the phone's
        side on this computer."""
        self.home = home
        self.phone_host = phone_host.strip().lower()
        self.port = port
        self.sent = sent
        self._server: ThreadingHTTPServer | None = None

    @property
    def local_origin(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def phone_origin(self) -> str:
        if self.phone_host == LOCAL_TEST_HOST:
            return f"http://localhost:{self.port}"
        return f"https://{self.phone_host}"

    def start(self) -> None:
        pages = self

        class Handler(_Handler):
            owner = pages

        self._server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        self._server.daemon_threads = True
        self.port = int(self._server.server_address[1])
        threading.Thread(target=self._server.serve_forever, name="phone-pages", daemon=True).start()
        SERVING.set()

    def close(self) -> None:
        SERVING.clear()
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    @contextmanager
    def chain(self) -> Iterator[tuple[Settings, Context, DeviceRepo]]:
        settings = load(self.home)
        with chain_for(settings) as ctx:
            yield settings, ctx, DeviceRepo(ctx.posts.db)

    # -- what the pages show and do

    def waiting(self) -> list[Waiting]:
        with self.chain() as (settings, ctx, _):
            found = agenda(ctx, (), _unused).to_approve
            out = []
            for post_id, group in groupby(sorted(found, key=lambda t: (t.post_id, t.id)), key=lambda t: t.post_id):
                posts, blocked = [], []
                for record in group:
                    screen = review_screen(ctx, record, settings.timezone)
                    if screen.problems:
                        blocked.append(screen.network)
                    else:
                        posts.append(Post(record.id, screen))
                video = ctx.posts.get(post_id).source_path
                out.append(Waiting(post_id, video, tuple(posts), tuple(blocked)))
        return out

    def approve(self, post_id: int, digests: list[str], device: Device, login: str) -> list[str]:
        """Approve the posts of one video whose digests the phone sent back, each on its own. Returns a sentence
        per network for the person."""
        said, approved = [], []
        wanted = set(digests)
        with self.chain() as (_, ctx, _devices):
            for record in ctx.targets.for_post(post_id):
                if record.state is not State.DRAFTED:
                    continue
                network = NETWORKS.get(record.platform, record.platform)
                try:
                    digest = approval_digest(ctx.request_for(record))
                    if digest not in wanted:
                        continue  # left out on the phone, or changed since it was shown
                    approve(ctx, record.id, shown_digest=digest, via=_via(device, login))
                    approved.append(record.id)
                    said.append(f"{network}: approved. It goes out by itself.")
                except KNOWN as err:
                    said.append(f"{network}: not approved. {sentence(err)}")
        for target in approved:
            self.sent(target)
        if not said:
            said.append("Nothing was approved: this post changed or was already answered. Look at the list again.")
        return said

    def video(self, post_id: int) -> Path | None:
        """The video of a post that waits for the person, and only such a one. Looked up without the review
        screens: a player asks for many byte ranges, and each screen asks the networks about the account."""
        with self.chain() as (_, ctx, _devices):
            if any(t.post_id == post_id for t in agenda(ctx, (), _unused).to_approve):
                return ctx.posts.get(post_id).source_path
        return None


def _unused(_: Path) -> str:
    """The agenda's fingerprint, never called here: the phone's page passes it no folder to look in."""
    raise AssertionError("the phone's page lists no folder")


def _via(device: Device, login: str) -> str:
    who = f" ({login})" if login else ""
    return f"phone {device.id}: {device.name}{who}"[:120]


class _Handler(BaseHTTPRequestHandler):
    owner: PhonePages
    server_version = "video-chain"
    sys_version = ""

    def log_message(self, format: str, *args: object) -> None:
        return

    # -- which side

    def _side(self) -> str | None:
        """`computer`, `phone`, or None after answering a request that is neither."""
        host = (self.headers.get("Host") or "").lower()
        proxied = any(self.headers.get(name) for name in PROXIED)
        if host == self.owner.local_origin.removeprefix("http://") and not proxied:
            return "computer"
        phone = self.owner.phone_origin.split("://", 1)[1]
        local_test = self.owner.phone_host == LOCAL_TEST_HOST
        if host == phone and (local_test or self.headers.get(TAILSCALE_USER)):
            return "phone"
        self._page(HTTPStatus.MISDIRECTED_REQUEST, "Open this page from your phone, through your private network.", [])
        return None

    def _device(self) -> Device | None:
        try:
            jar = SimpleCookie(self.headers.get("Cookie") or "")
        except CookieError:
            return None
        morsel = jar.get(COOKIE)
        if morsel is None:
            return None
        with self.owner.chain() as (_, ctx, devices):
            return devices.device_for(morsel.value, ctx.clock.now())

    # -- routing

    def do_GET(self) -> None:
        side = self._side()
        if side is None:
            return
        url = urlsplit(self.path)
        try:
            if side == "computer":
                self._phones() if url.path == "/" else self._nothing()
                return
            if url.path == "/pair":
                code = parse_qs(url.query).get("code", [""])[0]
                self._pair_form(code)
                return
            device = self._device()
            if device is None:
                self._not_paired()
                return
            if url.path == "/":
                self._list()
                return
            parts = url.path.strip("/").split("/")
            if len(parts) == 2 and parts[0] == "video" and parts[1].isdigit():
                path = self.owner.video(int(parts[1]))
                if path is None:
                    self._nothing()
                    return
                send_video(self, path, self._nothing)
                return
            self._nothing()
        except KNOWN as err:
            self._page(HTTPStatus.SERVICE_UNAVAILABLE, "video-chain is not ready", [sentence(err)])

    def do_POST(self) -> None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_FORM:  # a form with no field (Pair a phone) has an empty body
            self.close_connection = True
            self._page(HTTPStatus.BAD_REQUEST, "That request was not understood.", [])
            return
        form = parse_qs(self.rfile.read(length).decode("utf-8", "replace")) if length else {}
        side = self._side()
        if side is None:
            return
        origin = self.owner.local_origin if side == "computer" else self.owner.phone_origin
        if self.headers.get("Origin") != origin:
            self._page(HTTPStatus.FORBIDDEN, "This must come from its own page.", [])
            return
        path = urlsplit(self.path).path
        try:
            if side == "computer" and path == "/pair":
                self._pairing()
            elif side == "computer" and path == "/remove":
                self._remove(form.get("device", [""])[0])
            elif side == "phone" and path == "/pair":
                self._paired(form.get("code", [""])[0], form.get("name", [""])[0])
            elif side == "phone" and path == "/approve":
                self._approve(form)
            else:
                self._nothing()
        except KNOWN as err:
            self._page(HTTPStatus.SERVICE_UNAVAILABLE, "video-chain is not ready", [sentence(err)])

    # -- the computer's side

    def _phones(self, extra: str = "") -> None:
        with self.owner.chain() as (settings, _, devices):
            paired = devices.paired()
            tz = settings.timezone
        rows = "".join(
            f"<li><div class=name><strong class=network>{_e(d.name)}</strong>"
            f"<p>Paired {_e(_day(d.paired_at, tz))}"
            f"{f', last used {_e(_day(d.last_seen_at, tz))}' if d.last_seen_at else ''}</p></div>"
            f'<form method="post" action="/remove"><input type="hidden" name="device" value="{d.id}">'
            f"<button class=no>Remove</button></form></li>"
            for d in paired
        )
        listed = f"<ul class=ends>{rows}</ul>" if paired else "<p class=lead>No phone is paired yet.</p>"
        body = (
            f"<main class=side><h1>Your phones</h1>"
            f"<p class=lead>A paired phone can approve posts from {_e(self.owner.phone_origin)}. "
            f"Remove one you lost or gave away: it stops working at once.</p>{extra}{listed}"
            f'<form method="post" action="/pair"><div class=answer><button class=yes>Pair a phone</button></div></form>'
            f"<p class=small>Pair only a phone nobody else uses. It needs your private network (Tailscale) on both "
            f"this computer and the phone.</p></main>"
        )
        self._html(HTTPStatus.OK, "Your phones", body)

    def _pairing(self) -> None:
        with self.owner.chain() as (_, ctx, devices):
            code = devices.start_pairing(ctx.clock.now())
        link = f"{self.owner.phone_origin}/pair?code={quote(code)}"
        qr = segno.make(link, error="m").svg_inline(scale=6, dark="#000", light="#fff", border=4)
        extra = (
            f"<section class=place><h2>Scan this with your phone</h2><div class=qr>{qr}</div>"
            f"<p class=small>Or open {_e(link)} on it. The code works once, for five minutes.</p></section>"
        )
        self._phones(extra)

    def _remove(self, device: str) -> None:
        done = False
        if device.isdigit():
            with self.owner.chain() as (_, ctx, devices):
                done = devices.remove(int(device), ctx.clock.now())
        said = "That phone is removed: it cannot approve anything now." if done else "That phone was already removed."
        self._phones(f"<p class=lead>{_e(said)}</p>")

    # -- the phone's side

    def _pair_form(self, code: str) -> None:
        with self.owner.chain() as (_, ctx, devices):
            usable = devices.pairing_open(code, ctx.clock.now())
        if not usable:
            self._page(
                HTTPStatus.GONE,
                "This pairing code has run out",
                [f"It works once, for five minutes. On your computer, open {self.owner.local_origin} for a new one."],
            )
            return
        body = (
            "<main class=side><h1>Pair this phone</h1>"
            "<p class=lead>Give it a name you will recognise in the list on your computer.</p>"
            '<form method="post" action="/pair">'
            f'<input type="hidden" name="code" value="{_e(code)}">'
            '<label class=field>Name<input type="text" name="name" maxlength="40" autocomplete="off" '
            'value="My phone"></label><div class=answer><button class=yes>Pair</button></div></form>'
            "<p class=small>Only pair a phone that nobody else uses.</p></main>"
        )
        self._html(HTTPStatus.OK, "Pair this phone", body)

    def _paired(self, code: str, name: str) -> None:
        with self.owner.chain() as (_, ctx, devices):
            try:
                _, key = devices.pair(code, name, ctx.clock.now())
            except PairingRefused as err:
                self._page(HTTPStatus.FORBIDDEN, "This phone was not paired", [sentence(err)])
                return
        cookie = f"{COOKIE}={key}; Path=/; Max-Age={COOKIE_LASTS}; Secure; HttpOnly; SameSite=Strict"
        self._redirect("/", {"Set-Cookie": cookie})

    def _not_paired(self) -> None:
        self._page(
            HTTPStatus.UNAUTHORIZED,
            "This phone is not paired",
            [f"On your computer, open {self.owner.local_origin} and press Pair a phone. Then scan the code."],
        )

    def _list(self, said: list[str] | None = None) -> None:
        waiting = self.owner.waiting()
        top = "".join(f"<p class=lead>{_e(line)}</p>" for line in said or [])
        if not waiting:
            body = (
                f"<main class=side><h1>Nothing waits for you</h1>{top}"
                "<p class=lead>When your agent prepares a post, it shows up here.</p></main>"
            )
            self._html(HTTPStatus.OK, "Nothing waits for you", body)
            return
        videos = "".join(_waiting(w) for w in waiting)
        body = f"<main class=side><h1>Waiting for your yes</h1>{top}{videos}</main>"
        self._html(HTTPStatus.OK, "Waiting for your yes", body)

    def _approve(self, form: dict[str, list[str]]) -> None:
        device = self._device()
        if device is None:
            self._not_paired()
            return
        post = form.get("post", [""])[0]
        digests = form.get("digest", [])
        if not post.isdigit() or not digests:
            self._list(["Pick at least one place to post, then press the button again."])
            return
        login = self.headers.get(TAILSCALE_USER, "")
        said = self.owner.approve(int(post), digests, device, login)
        self._list(said)

    # -- responses

    def _nothing(self) -> None:
        self._page(HTTPStatus.NOT_FOUND, "Nothing here.", [])

    def _redirect(self, where: str, extra: dict[str, str]) -> None:
        nonce = secrets.token_urlsafe(16)
        self.send_response(HTTPStatus.SEE_OTHER)
        for name, value in {**security_headers(nonce), **extra, "Location": where}.items():
            self.send_header(name, value)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _page(self, status: HTTPStatus, title: str, paragraphs: list[str]) -> None:
        text = "".join(f"<p class=lead>{_e(p)}</p>" for p in paragraphs)
        self._html(status, title, f"<main class=side><h1>{_e(title)}</h1>{text}</main>")

    def _html(self, status: HTTPStatus, title: str, body: str) -> None:
        nonce = secrets.token_urlsafe(16)
        page = document(nonce, title, body).encode("utf-8")
        self.send_response(status)
        for name, value in security_headers(nonce).items():
            self.send_header(name, value)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(page)


def _waiting(waiting: Waiting) -> str:
    """One video: the film, each network's post with a switch, and one button for all of them."""
    blocked = ""
    if waiting.blocked:
        blocked = f"<p class=small>Fix first, in the chat: {_e(names(list(waiting.blocked)))}.</p>"
    if not waiting.posts:
        return f"<section class=place>{blocked}</section>"
    later = [post.screen.scheduled for post in waiting.posts]
    button = "Schedule" if all(later) else "Post and schedule" if any(later) else "Post now"
    choose = len(waiting.posts) > 1
    places = '<button formmethod="dialog" hidden></button>' if choose else ""
    places += "".join(place(post.screen, True, choose=choose) for post in waiting.posts)
    public = [post.screen.network for post in waiting.posts if post.screen.public]
    seen = f"<p class=seen>Everyone will be able to see it on {_e(names(public))}</p>" if public else ""
    film = (
        f'<video class=film src="/video/{waiting.post_id}#t=0.5" controls playsinline preload="metadata"></video>'
        if waiting.video.is_file()
        else ""
    )
    return (
        f'<form method="post" action="/approve" class=video>{film}'
        f'<input type="hidden" name="post" value="{waiting.post_id}">{places}{blocked}'
        f"<div class=answer>{seen}<button name=decision value=approve class=yes>{_e(button)}</button></div></form>"
    )


def _day(at: datetime, tz: ZoneInfo) -> str:
    local = at.astimezone(tz)
    return f"{local:%b} {local.day}, {local:%H:%M}"


def _e(value: object) -> str:
    return html.escape(str(value))
