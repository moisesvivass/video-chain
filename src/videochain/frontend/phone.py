"""The phone on the approval page: the video as it will look on each network (TikTok, Instagram Reels, YouTube
Shorts), with the account, the text and the main settings where the app puts them, and a switch between them.

No script: the switch is a set of radio buttons placed outside the form, so nothing of it is ever sent, and the
style in page_look shows the look that is picked. Every value is escaped, and the phone is hidden from screen
readers: the list next to it says the same in words."""

from __future__ import annotations

import html
from collections.abc import Sequence

from .page_look import LOOKS, icon, network_mark
from .screen import Screen

SURFACES = {"TikTok": ("tiktok", "TikTok"), "Instagram": ("reels", "Reels"), "YouTube": ("shorts", "Shorts")}
"""The network's name for where a vertical video shows, and the look of it. Any other network gets a plain look."""

_RAILS = {
    "tiktok": ("heart", "comment", "bookmark", "share"),
    "reels": ("heart", "comment", "send", "more"),
    "shorts": ("like", "dislike", "comment", "share", "remix"),
    "other": ("heart", "comment", "share"),
}


def surface(screen: Screen) -> tuple[str, str]:
    """(look, name): how the post is shown, and what the person calls that place."""
    return SURFACES.get(screen.network, ("other", screen.network))


def seen_icon(screen: Screen) -> str:
    return "everyone" if screen.public else "link" if "link" in screen.who else "lock"


def seen_words(screen: Screen) -> str:
    return screen.who if "(" in screen.who else f"{screen.who} can see it"


def phone_stage(screens: Sequence[Screen], source: str | None, file: str) -> str:
    """The left half of an approval page. `source` is the video's address, None when the file is gone; then the
    phone still shows how the words sit, over a black screen."""
    screens = screens[:LOOKS]  # the style has rules for this many; one video never goes to more
    picks = "".join(
        f'<input type="radio" class=pick name="look" id="look-{i}"{" checked" if i == 0 else ""}>'
        for i in range(len(screens))
    )
    labels = "".join(
        f'<label for="look-{i}">{network_mark(screen.network)}{_e(surface(screen)[1])}</label>'
        for i, screen in enumerate(screens)
    )
    if source is None:
        glow, shot = "", "<span class=empty>The video file is not there any more.</span>"
        note = ""
    else:
        glow = (
            f'<video class=glow src="{source}#t=0.5" muted playsinline preload="metadata" tabindex="-1" '
            'aria-hidden="true"></video>'
        )
        # Muted and playing on its own, as in the feed; its controls turn the sound on.
        shot = f'<video class=shot src="{source}" autoplay muted loop controls playsinline></video>'
        note = f"<p class=small>Won't play here? Open it from your computer: {_e(file)}</p>"
    looks = "".join(_look(i, screen) for i, screen in enumerate(screens))
    says = "".join(_says(i, screen) for i, screen in enumerate(screens))
    nav = "".join(icon(name) if name != "plus" else f"<span class=add>{icon(name)}</span>" for name in _NAV)
    return (
        f"<div class='stage phones'>{glow}{picks}"
        f'<div class=switch role="group" aria-label="See it as on">{labels}</div>'
        "<div class=phone><div class=screen>"
        f'<div class=bar aria-hidden="true"><span>9:41</span><span class=cell></span></div>'
        f"<div class=view>{shot}{looks}</div>"
        f'<div class=nav aria-hidden="true">{nav}</div>'
        f"</div></div>{says}{note}</div>"
    )


_NAV = ("home", "search", "plus", "inbox", "person")


def _look(i: int, screen: Screen) -> str:
    """What the network's app lays over the video: its top, the buttons down the side, and the account, the text
    and the sound at the bottom, cut where the app cuts them."""
    look, name = surface(screen)
    account = _e(screen.account)
    face = f"<span class=face>{_e(_initial(screen.account))}</span>"
    byline = f"<span class=byline>{face}<b class=who>{account}</b>"
    words = screen.title or screen.text if look == "shorts" else screen.text
    text = f"<span class=words>{_e(words)}</span>" if words else ""
    sound = "Sound removed" if screen.muted else None
    if look == "tiktok":
        top = "<span>Following</span><b>For You</b>"
        tune = _tune(sound or f"Original sound - {screen.account}")
        foot = f"<b class=who>{account}</b>{text}{tune}"
    elif look == "reels":
        top = f"<b>{_e(name)}</b>"
        tune = _tune(sound or f"{screen.account} · Original audio")
        foot = f"{byline}<span class=follow>Follow</span></span>{text}{tune}"
    elif look == "shorts":
        top = ""
        tune = _tune(sound) if sound else ""
        foot = f"{byline}<span class=follow>Subscribe</span></span>{text}{tune}"
    else:
        top = f"<b>{_e(name)}</b>"
        foot = f"{byline}</span>{text}{_tune(sound) if sound else ''}"
    rail = (face if look == "tiktok" else "") + "".join(icon(glyph) for glyph in _RAILS[look])
    return (
        f'<div class="ui ui-{i} {look}" aria-hidden="true"><div class=top>{top}</div>'
        f"<div class=rail>{rail}</div><div class=foot>{foot}</div></div>"
    )


def _tune(said: str) -> str:
    return f"<span class=tune>{icon('music')}<span>{_e(said)}</span></span>"


def _says(i: int, screen: Screen) -> str:
    """The main settings, under the phone: who sees it, when it goes out, and the sound if it is removed."""
    at = screen.when.partition(". ")[0]
    items = [
        f"<li{' class=open' if screen.public else ''}>{icon(seen_icon(screen))}{_e(seen_words(screen))}</li>",
        f"<li>{icon('time')}{_e(at)}</li>",
        *([f"<li>{icon('muted')}Sound removed</li>"] if screen.muted else []),
    ]
    return f'<ul class="says says-{i}" aria-hidden="true">{"".join(items)}</ul>'


def _initial(account: str) -> str:
    return next((c.upper() for c in account if c.isalnum()), "?")


def _e(value: object) -> str:
    return html.escape(str(value))
