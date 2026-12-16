"""The setup page: the person connects their networks in their own browser, with no terminal and no settings
form. For each network it says where it stands, walks them through getting its two keys, takes the keys, and
signs in.

Why a page and not the extension's settings form: the form is read only when the chat app starts, so a person
who pasted their keys there had to quit and reopen the app, then come back to clear the secret. Here the keys go
from the page to the sign-in, and the secret to the computer's password store once the network accepts it. They
never pass through the chat, so the agent never sees them, and the page never shows a secret again.

The page is served like the approval page, on 127.0.0.1 at an address with a random code the agent never sees,
and it guards against the same things:
- Another website posting keys or starting a sign-in: a form is accepted only from the page's own origin.
- DNS rebinding: requests must name 127.0.0.1 and this port in their `Host` header.
- A secret left in the browser: the form answers with a redirect, so a reload or the back button sends nothing
  again, the secret box is never filled in, and nothing is cached.
- Scripts and framing: no JavaScript, a strict Content-Security-Policy, no framing.
"""

from __future__ import annotations

import html
import secrets
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Literal
from urllib.parse import parse_qs

from .approval_page import security_headers
from .known import KNOWN
from .onboard import LABELS, NetworkSetup
from .page_look import document, icon, network_mark
from .screen import NETWORKS as NAMES

EXPIRES_AFTER = 60 * 60  # seconds the page stays valid after it was last opened
MAX_FORM = 4096  # bytes: a network's name and two keys
MAX_KEY = 512  # characters, for either key: the longest real one is under 200

Start = Callable[[str, str, str], None]
"""Start signing in to a network in the background, with the client ID and secret typed on the page ("" when
the network already has them)."""


@dataclass(frozen=True)
class Signing:
    """How the latest sign-in to a network went: still going, done (`said` names the account), or failed."""

    state: Literal["running", "done", "failed"]
    said: str = ""


@dataclass(frozen=True)
class Step:
    text: str
    link: str = ""
    link_text: str = ""


@dataclass(frozen=True)
class Guide:
    """How a person gets a network's two keys, in a few steps on the page, and the full guide for the rest."""

    time: str
    steps: tuple[Step, ...]
    full: str
    note: str = ""


GUIDE_URL = "https://github.com/moisesvivass/video-chain/blob/main/docs/setup/{}.md"
GUIDES: dict[str, Guide] = {
    "youtube": Guide(
        time="About 10 minutes",
        steps=(
            Step(
                "Sign in with the Google account that owns your channel. Keep Desktop app, accept the terms and "
                "press Continue.",
                "https://console.cloud.google.com/auth/overview/personal?clientType=desktop",
                "Open Google Cloud",
            ),
            Step("Copy the Client ID and the Client secret into the boxes below. Google shows the secret only once."),
            Step(
                "Turn on YouTube for it: check that the project at the top is the one you just made, then press "
                "Enable.",
                "https://console.cloud.google.com/apis/library/youtube.googleapis.com",
                "Open the YouTube API",
            ),
        ),
        full=GUIDE_URL.format("youtube"),
        note="It is free and needs no payment card.",
    ),
    "instagram": Guide(
        time="About 30 minutes",
        steps=(
            Step(
                "Your Instagram has to be a professional account (Business or Creator), linked to a Facebook Page.",
            ),
            Step(
                "Make a Meta developer app for it, following the guide step by step.",
                GUIDE_URL.format("meta"),
                "Open the Instagram guide",
            ),
            Step("Copy the App ID and the App secret from the app's Basic settings, and paste them below."),
        ),
        full=GUIDE_URL.format("meta"),
        note="Reels are always public: Instagram has no private posts.",
    ),
    "tiktok": Guide(
        time="About 30 minutes",
        steps=(
            Step(
                "Make a TikTok developer app, following the guide step by step.",
                GUIDE_URL.format("tiktok"),
                "Open the TikTok guide",
            ),
            Step("Copy the Client key and the Client secret, and paste them below."),
        ),
        full=GUIDE_URL.format("tiktok"),
        note="Until TikTok reviews your app, your posts stay private: only you see them.",
    ),
}
FIRST = "youtube"  # the quickest to set up, so the page suggests starting there


class SetupPages:
    """Serves the setup page on 127.0.0.1 from a background thread, started on the first `open`."""

    def __init__(
        self,
        networks: Callable[[], Sequence[NetworkSetup]],
        start: Start,
        signing: Callable[[str], Signing | None],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._networks = networks
        self._start_sign_in = start
        self._signing = signing
        self._clock = clock
        self._code: str | None = None
        self._expires = 0.0
        self._asked: dict[str, str] = {}  # by network: what the person has to fix in its form
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None

    @property
    def origin(self) -> str:
        assert self._server is not None
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    def open(self) -> str:
        """A new address for the page. An older one stops working, so only the latest link opens it."""
        self._start()
        with self._lock:
            self._code = secrets.token_urlsafe(32)
            self._expires = self._clock() + EXPIRES_AFTER
            self._asked.clear()
        return f"{self.origin}/setup/{self._code}"

    def is_open(self) -> bool:
        """Whether a page opened earlier still works: then the person may still be on it, mid sign-in."""
        with self._lock:
            return self._code is not None and self._clock() < self._expires

    def close(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    def _start(self) -> None:
        with self._lock:
            if self._server is not None:
                return
            pages = self

            class Handler(_Handler):
                owner = pages

            self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            self._server.daemon_threads = True
            threading.Thread(target=self._server.serve_forever, name="setup-page", daemon=True).start()

    def _valid(self, code: str) -> bool:
        """Whether `code` is the live one. Each visit keeps it alive for another hour."""
        with self._lock:
            live = (
                self._code is not None
                and secrets.compare_digest(code.encode(), self._code.encode())
                and self._clock() < self._expires
            )
            if live:
                self._expires = self._clock() + EXPIRES_AFTER
            return live

    def _connect(self, network: str, client_id: str, secret: str) -> None:
        """Start the sign-in, or say what has to change first. The page asks only for the keys still missing,
        so exactly those have to be there."""
        found = {n.network: n for n in self._networks()}.get(network)
        if found is None:
            return
        typed = {LABELS[network][0]: client_id, LABELS[network][1]: secret}
        missing = [_field(label) for label in found.empty if not typed[label]]
        current = self._signing(network)
        if current is not None and current.state == "running":
            asked = "A sign-in is already open in your browser. Finish it, or wait five minutes and try again."
        elif missing:
            asked = f"Paste the {' and the '.join(missing)}."
        elif len(client_id) > MAX_KEY or len(secret) > MAX_KEY:
            asked = "That does not look like a key. Copy it again."
        else:
            asked = ""
        with self._lock:
            if asked:
                self._asked[network] = asked
                return
            self._asked.pop(network, None)
        wanted = set(found.empty)  # a key the person did not need to type is not taken from the form
        self._start_sign_in(
            network,
            client_id if LABELS[network][0] in wanted else "",
            secret if LABELS[network][1] in wanted else "",
        )

    def _asking(self, network: str) -> str:
        with self._lock:
            return self._asked.get(network, "")


class _Handler(BaseHTTPRequestHandler):
    owner: SetupPages
    server_version = "video-chain"
    sys_version = ""

    def log_message(self, format: str, *args: object) -> None:
        return  # a request line can carry the page's code

    def do_GET(self) -> None:
        if not self._host_ok():
            return
        parts = self.path.split("?", 1)[0].strip("/").split("/")
        if len(parts) == 2 and parts[0] == "setup" and self.owner._valid(parts[1]):
            try:
                self._setup(parts[1])
            except KNOWN as err:  # a settings file that does not load: say why, in place of the page
                self._message(HTTPStatus.OK, "Something needs fixing first", _sentence(str(err)))
            return
        self._message(HTTPStatus.NOT_FOUND, "This page has closed", "Go back to the chat and ask to set up again.")

    def do_POST(self) -> None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 < length <= MAX_FORM:
            self.close_connection = True  # an unread body cannot be left for the next request
            self._message(HTTPStatus.BAD_REQUEST, "That did not work", "Go back and try again.")
            return
        body = self.rfile.read(length)
        if not self._host_ok():
            return
        parts = self.path.split("?", 1)[0].strip("/").split("/")
        if self.headers.get("Origin") != self.owner.origin:
            self._message(HTTPStatus.FORBIDDEN, "That did not work", "Keys are taken only from the setup page.")
            return
        if not (len(parts) == 2 and parts[0] == "setup" and self.owner._valid(parts[1])):
            self._message(HTTPStatus.NOT_FOUND, "This page has closed", "Go back to the chat and ask to set up again.")
            return
        form = parse_qs(body.decode("utf-8", "replace"))
        network = form.get("network", [""])[0]
        if network in GUIDES:
            client_id = form.get("client_id", [""])[0].strip()
            secret = form.get("client_secret", [""])[0].strip()
            try:
                self.owner._connect(network, client_id, secret)
            except KNOWN as err:
                self._message(HTTPStatus.OK, "Something needs fixing first", _sentence(str(err)))
                return
        # Post, then redirect: a reload of the page that follows sends nothing again.
        self.send_response(HTTPStatus.SEE_OTHER)
        for name, value in security_headers(secrets.token_urlsafe(16)).items():
            self.send_header(name, value)
        self.send_header("Location", f"/setup/{parts[1]}#{network if network in GUIDES else 'top'}")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _host_ok(self) -> bool:
        if self.headers.get("Host") == self.owner.origin.removeprefix("http://"):
            return True
        self._message(HTTPStatus.MISDIRECTED_REQUEST, "Open this page from the address video-chain gave", "")
        return False

    def _html(self, status: HTTPStatus, title: str, body: str, refresh: str = "") -> None:
        nonce = secrets.token_urlsafe(16)
        page = document(nonce, title, body, refresh=refresh, style=_STYLE).encode("utf-8")
        self.send_response(status)
        for name, value in security_headers(nonce).items():
            self.send_header(name, value)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    def _message(self, status: HTTPStatus, title: str, said: str) -> None:
        lead = f"<p class=lead>{_e(said)}</p>" if said else ""
        self._html(status, title, f"<main><h1>{_e(title)}</h1>{lead}</main>")

    def _setup(self, code: str) -> None:
        networks = list(self.owner._networks())
        signings = {n.network: self.owner._signing(n.network) for n in networks}
        running = any(s is not None and s.state == "running" for s in signings.values())
        done = [n for n in networks if n.state == "connected"]
        if done:
            lead = (
                "You are ready to post. Go back to the chat and say which video to post, and where. "
                "You can connect more places any time."
            )
        else:
            lead = (
                "Connect the places you post to. Start with YouTube: it is the quickest. "
                "Your keys go straight to this computer's password store, never into the chat."
            )
        sections = "".join(_network(code, n, signings[n.network], self.owner._asking(n.network)) for n in networks)
        title = "You are set up" if done else "Set up video-chain"
        body = (
            f"<main class=setup><h1 id=top>{_e(title)}</h1><p class=lead>{_e(lead)}</p>{sections}"
            "<p class=small>Everything stays on this computer. video-chain has no account and no server.</p></main>"
        )
        self._html(HTTPStatus.OK, title, body, refresh=f"/setup/{code}" if running else "")


def _network(code: str, setup: NetworkSetup, signing: Signing | None, asked: str) -> str:
    """One network: its state, and what the person does next."""
    network, guide = setup.network, GUIDES[setup.network]
    name = NAMES[network]
    if signing is not None and signing.state == "running":
        badge, state = "<span class='sign working'></span>", "Waiting for you to sign in"
        rest = (
            f"<p class=keep>A {_e(name)} sign-in opened in a new tab. Finish there, then come back: this page "
            "updates by itself. It waits five minutes.</p>"
        )
        return _section(network, name, state, badge, rest)
    if setup.state == "connected":
        # The head already says Connected: the line under it only says more when a sign-in just ended here.
        said = signing.said if signing is not None and signing.state == "done" else ""
        badge = f"<span class='sign done'>{icon('done')}</span>"
        return _section(network, name, "Connected", badge, f"<p class=keep>{_e(said)}</p>" if said else "")
    trouble = ""
    if asked:
        trouble = f"<p class=trouble role=alert>{_e(asked)}</p>"
    elif signing is not None and signing.state == "failed":
        trouble = f"<p class=trouble role=alert>That did not connect. {_e(_sentence(signing.said))}</p>"
    action = f"Connect {name}"
    form_start = (
        f'<form method="post" action="/setup/{_e(code)}"><input type="hidden" name="network" value="{network}">'
    )
    if setup.state == "ready":
        rest = (
            f"{trouble}<p class=keep>Your keys are in. Sign in with the account you post from.</p>"
            f"{form_start}<button class=yes>{_e(action)}</button></form>"
        )
        return _section(network, name, "Ready to connect", "", rest)
    id_label, secret_label = LABELS[network]
    steps = "".join(
        f"<li>{_e(step.text)}"
        + (
            f' <a href="{_e(step.link)}" target="_blank" rel="noopener noreferrer">{_e(step.link_text)}</a>'
            if step.link
            else ""
        )
        + "</li>"
        for step in guide.steps
    )
    how = (
        f"<p class=keep>{_e(guide.time)}, once. {_e(guide.note)}</p><ol class=steps>{steps}</ol>"
        f"{form_start}"
        + "".join(
            f'<label class=field>{_e(_field(label))}<input type="{kind}" name="{name}" maxlength="{MAX_KEY}" '
            f'autocomplete="off" spellcheck="false" autocapitalize="off" required></label>'
            for label, kind, name in ((id_label, "text", "client_id"), (secret_label, "password", "client_secret"))
            if label in setup.empty
        )
        + f"<button class=yes>{_e(action)}</button></form>"
        f'<p class=small>Stuck? <a href="{_e(guide.full)}" target="_blank" rel="noopener noreferrer">'
        "The full guide</a> has every screen.</p>"
    )
    if network == FIRST:
        return _section(network, name, "Start here", "", trouble + how)
    # The others wait folded, so the page asks for one thing at a time. One the person was working on stays open.
    unfold = " open" if trouble else ""
    rest = f"{trouble}<details{unfold}><summary>Set up {_e(name)}</summary>{how}</details>"
    return _section(network, name, "Not connected", "", rest)


def _section(network: str, name: str, state: str, badge: str, rest: str) -> str:
    return (
        f'<section class=place id="{network}" aria-label="{_e(name)}"><div class=head>{network_mark(name)}'
        f"<span class=name><strong class=network>{_e(name)}</strong><span class=small>{_e(state)}</span></span>"
        f"{badge}</div><div class=rest>{rest}</div></section>"
    )


def _field(label: str) -> str:
    """A field's own name, as the network's screen shows it: "Client ID" from "YouTube: client ID"."""
    name = label.partition(": ")[2].removeprefix("Meta ")
    return name[:1].upper() + name[1:]


def _sentence(said: str) -> str:
    said = said.strip().rstrip(".")
    return f"{said[:1].upper()}{said[1:]}." if said else ""


def _e(value: object) -> str:
    return html.escape(str(value))


_STYLE = """
main.setup { padding-top: 8vh; }
.setup .place form { display: flex; flex-direction: column; gap: 14px; margin: 18px 0 10px; }
.setup .place form button { align-self: flex-start; }
.steps { margin: 0 0 8px; padding-left: 22px; }
.steps li { margin: 0 0 10px; padding-left: 4px; }
.steps a { font-weight: 650; white-space: nowrap; }
.trouble { margin: 14px 0; padding: 10px 14px; border-radius: 10px; background: var(--soft); color: var(--bad);
  font-weight: 600; }
.setup .keep { margin: 14px 0; }
.setup button.yes { animation: none; }
.setup details { margin-top: 12px; }
.setup summary { display: inline-flex; align-items: center; min-height: 44px; padding: 8px 18px; border-radius: 12px;
  background: var(--soft); font-weight: 650; cursor: pointer; list-style: none; }
.setup summary::-webkit-details-marker { display: none; }
.setup details[open] summary { margin-bottom: 4px; }
"""
