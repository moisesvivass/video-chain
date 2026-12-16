"""The phone on the approval page: the video as it will look on each network (TikTok, Instagram Reels, YouTube
Shorts), with the account, the text and the main settings where the app puts them, and a switch between them.

No script: the switch is a set of radio buttons placed outside the form, so nothing of it is ever sent, and the
style in page_look shows the look that is picked. A box under the phone takes the app's buttons away, for a screen
with no pointer to hover with. Every value is escaped. The app's look laid over the video is hidden from
screen readers; the settings under the phone are read out for the network that is picked, and the form next to it
says everything else."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence

from .page_look import LOOKS, esc, icon, network_mark
from .screen import Screen

SURFACES = {"TikTok": ("tiktok", "TikTok"), "Instagram": ("reels", "Reels"), "YouTube": ("shorts", "Shorts")}
"""The network's name for where a vertical video shows, and the look of it. Any other network gets a plain look."""

_RAILS = {
    "tiktok": ("heart", "comment", "bookmark", "share"),
    "reels": ("heart", "comment", "send", "more"),
    "shorts": ("like", "dislike", "comment", "share", "remix"),
    "other": ("heart", "comment", "share"),
}
_NAV = ("home", "search", "plus", "inbox", "person")


def surface(screen: Screen) -> tuple[str, str]:
    """(look, name): how the post is shown, and what the person calls that place."""
    return SURFACES.get(screen.network, ("other", screen.network))


def phone_stage(screens: Sequence[Screen], source: str | None) -> str:
    """The left half of an approval page. `source` is the video's address, None when the file is gone; then the
    phone still shows how the words sit, over a black screen. The networks' apps come first: a place with no app
    of its own (`local`, a folder on this computer) is shown last."""
    screens = sorted(screens, key=lambda screen: surface(screen)[0] == "other")  # stable: the networks keep order
    shown = screens[:LOOKS]  # the style has rules for this many
    picks = "".join(
        f'<input type="radio" class=pick name="look" id="look-{i}"{" checked" if i == 0 else ""}>'
        for i in range(len(shown))
    )
    twice = {name for name, n in Counter(surface(screen)[1] for screen in shown).items() if n > 1}
    labels = "".join(_label(i, screen, twice) for i, screen in enumerate(shown))
    if source is None:
        glow, shot, note = "", "<span class=empty>The video file is not there any more.</span>", ""
    else:
        glow = (  # in a box of its own, so its blur past the edges never makes the stage scroll
            f'<div class=halo><video class=glow src="{source}#t=0.5" muted playsinline preload="metadata" '
            'tabindex="-1" aria-hidden="true"></video></div>'
        )
        # Muted and playing on its own, as in the feed; its controls pause it and turn the sound on. A vertical
        # video fills the screen edge to edge, as the apps show it; a wide one keeps its bands above and below.
        fit = " fill" if screens[0].vertical else ""
        shot = f'<video class="shot{fit}" src="{source}" autoplay muted loop controls playsinline></video>'
        note = ""
    if len(screens) > LOOKS:
        note += f"<p class=small>The phone shows the first {LOOKS}; the list says all {len(screens)}.</p>"
    looks = "".join(_look(i, screen) for i, screen in enumerate(shown))
    says = "".join(_says(i, screen) for i, screen in enumerate(shown))
    nav = "".join(icon(name) if name != "plus" else f"<span class=add>{icon(name)}</span>" for name in _NAV)
    return (
        f"<div class='stage phones'>{glow}{picks}"
        '<input type="checkbox" class=pick id="bare">'
        f'<div class=switch role="group" aria-label="See it as on">{labels}</div>'
        "<div class=phone><div class=screen>"
        '<div class=bar aria-hidden="true"><span>9:41</span><span class=cell></span></div>'
        f"<div class=view>{shot}{looks}</div>"
        f'<div class=nav aria-hidden="true">{nav}</div>'
        f"</div></div>{says}<label class=bare for=bare>Hide the app's buttons</label>{note}</div>"
    )


def _label(i: int, screen: Screen, twice: set[str]) -> str:
    """The network's mark and name; with two accounts on one network, the account says which is which."""
    name = surface(screen)[1]
    whose = f"<span class=whose>{esc(screen.name)}</span>" if name in twice else ""
    return f'<label for="look-{i}">{network_mark(screen.network)}{esc(name)}{whose}</label>'


def _look(i: int, screen: Screen) -> str:
    """What the network's app lays over the video: its top, the buttons down the side, and the account, the text
    and the sound at the bottom, cut where the app cuts them."""
    look, name = surface(screen)
    said = _in_app(screen.name, look)
    account = esc(said)
    face = f"<span class=face>{esc(_initial(said))}</span>"
    byline = f"<span class=byline>{face}<b class=who>{account}</b>"
    words = screen.title or screen.text if look == "shorts" else screen.text
    if screen.drafted:  # a draft takes the video only: the person pastes the text in the app
        words = ""
    text = f"<span class=words>{esc(words)}</span>" if words else ""
    removed = _tune("Sound removed") if screen.muted else ""
    if look == "tiktok":
        top = "<b>Draft in your TikTok app</b>" if screen.drafted else "<span>Following</span><b>For You</b>"
        foot = f"<b class=who>{account}</b>{text}{removed or _tune(f'Original sound - {said}')}"
    elif look == "reels":
        top = f"<b>{esc(name)}</b>"
        tune = removed or _tune(f"{said} · Original audio")
        foot = f"{byline}<span class=follow>Follow</span></span>{text}{tune}"
    elif look == "shorts":
        top = ""
        foot = f"{byline}<span class=follow>Subscribe</span></span>{text}{removed}"
    else:
        top = f"<b>{esc(name)}</b>"
        foot = f"{byline}</span>{text}{removed}"
    rail = (face if look == "tiktok" else "") + "".join(icon(glyph) for glyph in _RAILS[look])
    return (
        f'<div class="ui ui-{i} {look}" aria-hidden="true"><div class=top>{top}</div>'
        f"<div class=rail>{rail}</div><div class=foot>{foot}</div></div>"
    )


_HANDLE = re.compile(r"\(@([^()\s]+)\)$")


def _in_app(name: str, look: str) -> str:
    """The account as the app writes it over a video: its handle alone when there is one ("Bread at home
    (@breadathome)" is "@breadathome" on Shorts, "breadathome" on TikTok and Reels)."""
    found = _HANDLE.search(name)
    if found is None or look == "other":
        return name
    return f"@{found[1]}" if look == "shorts" else found[1]


def _tune(said: str) -> str:
    return f"<span class=tune>{icon('music')}<span>{esc(said)}</span></span>"


def _says(i: int, screen: Screen) -> str:
    """The main settings, under the phone: on which network, who sees it, when it goes out, and the sound if it is
    removed. Only the picked network's list is shown, and so read out; it names the network, so it is never read as
    the settings of the place next to it."""
    at = screen.when.partition(". ")[0]
    items = [
        f"<li class=on>{network_mark(screen.network)}{esc(screen.network)}</li>",
        f"<li{' class=open' if screen.public else ''}>{icon(screen.seen_icon)}{esc(screen.seen_words)}</li>",
        f"<li>{icon('time')}{esc(_sent(at) if screen.drafted else at)}</li>",
        *([f"<li>{icon('muted')}Sound removed</li>"] if screen.muted else []),
    ]
    return f'<ul class="says says-{i}" aria-label="{esc(screen.network)}">{"".join(items)}</ul>'


def _sent(at: str) -> str:
    """When a draft reaches the network's app."""
    return "Sent to the app right away" if at == "Right away" else f"Sent to the app on {at}"


def _initial(account: str) -> str:
    return next((c.upper() for c in account if c.isalnum()), "?")
