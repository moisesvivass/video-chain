"""How the pages in the browser look. The colour comes from the person's own video, blurred behind it, and from
the networks' marks; everything else stays black and white, so the post is what stands out.

No script and nothing from the internet: the style and the marks travel inside the page."""

from __future__ import annotations

import html
import re

HIDDEN = 'aria-hidden="true" focusable="false"'

_NOTE = "M12.6 5.4v9a2.9 2.9 0 1 1-2.9-2.9M12.6 5.4c.2 2.2 1.8 3.8 4 4"
NETWORK_MARKS = {
    "YouTube": (
        '<rect x="1" y="4.5" width="22" height="15" rx="4.6" fill="#f03"/><path d="M10 8.7v6.6l5.6-3.3z" fill="#fff"/>'
    ),
    "Instagram": (
        '<defs><linearGradient id="ig" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#ffb13d"/>'
        '<stop offset=".5" stop-color="#f1305f"/><stop offset="1" stop-color="#9b36d6"/></linearGradient></defs>'
        '<rect x="1.5" y="1.5" width="21" height="21" rx="6.2" fill="url(#ig)"/>'
        '<rect x="5.6" y="5.6" width="12.8" height="12.8" rx="4" fill="none" stroke="#fff" stroke-width="1.7"/>'
        '<circle cx="12" cy="12" r="3.1" fill="none" stroke="#fff" stroke-width="1.7"/>'
        '<circle cx="15.8" cy="8.2" r="1" fill="#fff"/>'
    ),
    "TikTok": (
        '<rect x="1.5" y="1.5" width="21" height="21" rx="6.2" fill="#000"/>'
        '<g fill="none" stroke-width="2.2">'
        f'<path d="{_NOTE}" stroke="#25f4ee" transform="translate(-.7 -.5)"/>'
        f'<path d="{_NOTE}" stroke="#fe2c55" transform="translate(.7 .5)"/><path d="{_NOTE}" stroke="#fff"/></g>'
    ),
}
_THUMB = (
    "M7.5 10.5v9h-3v-9zM7.5 10.5l3.6-6.3a1.8 1.8 0 0 1 3.3 1.3l-.9 3.7h4.8a1.9 1.9 0 0 1 1.9 2.2l-1.2 6.5"
    "a1.9 1.9 0 0 1-1.9 1.6H7.5"
)
ICON_SHAPES = {
    "everyone": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c5 5.4 5 12.6 0 18M12 3c-5 5.4-5 12.6 0 18"/>',
    "link": '<path d="M9.5 14.5l5-5M8 11l-2.2 2.2a3.5 3.5 0 0 0 5 5L13 16M16 13l2.2-2.2a3.5 3.5 0 0 0-5-5L11 8"/>',
    "lock": '<rect x="5" y="11" width="14" height="9.5" rx="2.6"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    "time": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5.2l3.4 2"/>',
    "muted": '<path d="M4 9.5v5h3.4L12 18.5v-13L7.4 9.5zM16 9.8l4.4 4.4M20.4 9.8L16 14.2"/>',
    "done": '<path d="M5 12.6l4.6 4.6L19.4 7"/>',
    "trouble": '<path d="M12 6.5v7M12 17.4v.1"/>',
    "skipped": '<path d="M6.5 12h11"/>',
    # What a network's app shows around a video, for the phone on the approval page: plain shapes, not its art.
    "heart": '<path d="M12 19.5s-7.5-4.6-7.5-10A4.3 4.3 0 0 1 12 6.8a4.3 4.3 0 0 1 7.5 2.7c0 5.4-7.5 10-7.5 10z"/>',
    "comment": '<path d="M4.5 11.5a7.5 6.5 0 1 1 3.4 5.4l-3.4 1.6 1.2-3.3a6.3 6.3 0 0 1-1.2-3.7z"/>',
    "share": '<path d="M13.5 5.5l6.5 6-6.5 6V14c-4.5 0-7.5 1.2-9.5 4.5.6-5.5 3.8-9 9.5-9.5z"/>',
    "bookmark": '<path d="M7 4.5h10v15l-5-3.6-5 3.6z"/>',
    "send": '<path d="M20.5 3.5L3.5 10.2l6.9 3 3 6.9zM10.4 13.2l10.1-9.7"/>',
    "more": '<path d="M6 12h.1M12 12h.1M18 12h.1" stroke-width="3"/>',
    "like": f'<path d="{_THUMB}"/>',
    "dislike": f'<path d="{_THUMB}" transform="rotate(180 12 12)"/>',
    "remix": '<path d="M4 8h12l-3-3M20 16H8l3 3"/>',
    "music": '<path d="M9 17.5V6l10-2v11.5"/><circle cx="6.5" cy="17.5" r="2.5"/><circle cx="16.5" cy="15.5" r="2.5"/>',
    "home": '<path d="M4 11l8-6.5 8 6.5v8.5h-5.5v-5h-5v5H4z"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.3 15.3l4.7 4.7"/>',
    "plus": '<path d="M12 6v12M6 12h12"/>',
    "inbox": '<rect x="4" y="6" width="16" height="12" rx="2.5"/><path d="M4.5 7.5l7.5 5.5 7.5-5.5"/>',
    "person": '<circle cx="12" cy="8.2" r="3.8"/><path d="M4.5 20c.8-3.8 3.7-5.6 7.5-5.6s6.7 1.8 7.5 5.6"/>',
}


def esc(value: object) -> str:
    """Any value, safe to put in the page's text or in a quoted attribute."""
    return html.escape(str(value))


def network_mark(network: str) -> str:
    """The network's mark, or nothing for a place that has none."""
    shape = NETWORK_MARKS.get(network)
    return f'<svg class=mark viewBox="0 0 24 24" {HIDDEN}>{shape}</svg>' if shape else ""


def icon(name: str) -> str:
    return f'<svg class=icon viewBox="0 0 24 24" {HIDDEN}>{ICON_SHAPES[name]}</svg>'


# The two palettes every screen shares: the pages in the browser and the screens inside the chat.
LIGHT = (
    "--ink: #0c0d10; --paper: #ffffff; --soft: #f2f3f5; --muted: #5c626d; --line: #e2e4e9; --act: #0c0d10; "
    "--act-ink: #ffffff; --open: #ffe9b8; --open-ink: #583b00; --good: #12804a; --bad: #b3261e; --stage: #17181c;"
)
DARK = (
    "--ink: #f3f4f6; --paper: #131418; --soft: #1f2127; --muted: #a3a9b5; --line: #2c2f37; --act: #ffffff; "
    "--act-ink: #0c0d10; --open: #4d3a10; --open-ink: #ffe0a0; --good: #57d393; --bad: #ff8f86; --stage: #08090b;"
)


def document(nonce: str, title: str, body: str, *, refresh: str = "", style: str = "") -> str:
    """The whole page. `refresh` is its own address, for a page that shows something still going on. `style` is
    what one kind of page adds to the shared look."""
    again = f'<meta http-equiv="refresh" content="3;url={html.escape(refresh)}">' if refresh else ""
    return (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<meta name="referrer" content="same-origin">{again}<title>{html.escape(title)} - video-chain</title>'
        f'<style nonce="{nonce}">{_STYLE}{style}</style></head>\n<body>{body}</body></html>\n'
    )


LOOKS = 8
"""How many networks the phone on the approval page can switch between: the style has rules for each, so the page
needs no script and no style of its own."""
_PICKED = "".join(
    f".stage > #look-{i}:checked ~ .switch [for=look-{i}] {{ background: #fff; color: #0c0d10; }}\n"
    f".stage > #look-{i}:focus-visible ~ .switch [for=look-{i}] {{ outline: 3px solid #2f6bff; }}\n"
    f".stage > #look-{i}:checked ~ .phone .ui-{i}, .stage > #look-{i}:checked ~ .says-{i} {{ display: flex; }}\n"
    for i in range(LOOKS)
)

_STYLE = (
    re.sub(
        r"\s*\n\s*",
        "\n",
        """
:root { color-scheme: light dark; @LIGHT@ }
@media (prefers-color-scheme: dark) { :root { @DARK@ } }
* { box-sizing: border-box; }
body { margin: 0; background: var(--paper); color: var(--ink); overflow-wrap: break-word;
  font: 16px/1.5 "Segoe UI Variable Text", "Segoe UI", system-ui, -apple-system, Roboto, sans-serif; }
h1 { margin: 0 0 10px; font: 650 34px/1.12 "Segoe UI Variable Display", "Segoe UI", system-ui, -apple-system, Roboto,
  sans-serif; letter-spacing: -0.028em; text-wrap: balance; }
.network { display: block; font-size: 19px; line-height: 1.25; font-weight: 650; letter-spacing: -0.01em; }
p { margin: 0 0 12px; }
a { color: inherit; }
svg { flex: none; }
.mark { width: 36px; height: 36px; }
.icon { width: 18px; height: 18px; fill: none; stroke: currentColor; stroke-width: 1.9; stroke-linecap: round;
  stroke-linejoin: round; }
.lead { color: var(--muted); font-size: 17px; max-width: 46ch; }
.small { color: var(--muted); font-size: 14px; margin: 0; }

main { max-width: 600px; margin: 0 auto; padding: 12vh 24px 48px; }
main.review { max-width: 1120px; padding: 32px 32px 0; display: grid; align-items: start; justify-content: center;
  grid-template-columns: minmax(300px, 400px) minmax(0, 580px); gap: clamp(32px, 5vw, 72px); }
.stage { position: sticky; top: 32px; height: calc(100vh - 64px); max-height: 920px; overflow: hidden;
  border-radius: 28px; background: var(--stage); display: flex; flex-direction: column; align-items: center;
  justify-content: center; gap: 16px; padding: 28px; }
.stage .glow { position: absolute; inset: -12%; width: 124%; height: 124%; object-fit: cover;
  filter: blur(72px) saturate(.8) brightness(.5); opacity: .45; pointer-events: none; }
.stage .film { position: relative; display: block; max-width: 100%; max-height: calc(100vh - 190px); min-height: 0;
  border-radius: 18px; background: #000; box-shadow: 0 18px 48px rgb(0 0 0 / .4); }
.stage p { position: relative; color: rgb(255 255 255 / .7); text-align: center; }
.side { padding: 28px 0 0; }

.place { padding: 22px 0 26px; border-top: 1px solid var(--line); }
.lead + .place, .lead + [hidden] + .place { margin-top: 28px; }
.head { display: flex; align-items: center; gap: 14px; min-height: 48px; }
label.head { cursor: pointer; }
.head .name { flex: 1; min-width: 0; }
.head .small { display: block; }
.facts { display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0 16px; padding: 0; list-style: none; }
.facts li { display: inline-flex; align-items: center; gap: 7px; padding: 6px 12px 6px 10px; border-radius: 10px;
  background: var(--soft); font-size: 15px; font-weight: 600; }
.facts li.open { background: var(--open); color: var(--open-ink); }
.keep { margin: -4px 0 16px; color: var(--muted); font-size: 15px; }
.post { padding: 14px 16px; border-radius: 14px; background: var(--soft); }
.post .title { font-size: 17px; line-height: 1.35; font-weight: 650; margin-bottom: 4px; }
.post .text { white-space: pre-wrap; max-width: 62ch; margin: 0; }
.post .small { margin: 8px 0 0; }
.label { margin: 18px 0 2px; color: var(--muted); font-size: 13px; font-weight: 600; letter-spacing: .02em; }
.also { margin: 0; padding: 0; list-style: none; font-size: 15px; line-height: 1.4; }
.also li { display: flex; gap: 10px; padding: 9px 0; border-bottom: 1px solid var(--line); }
.also li:last-child { border-bottom: 0; }
.also li::before { content: ""; flex: none; width: 5px; height: 5px; margin-top: .55em; border-radius: 50%;
  background: var(--muted); }
.also .shown { padding: 2px 8px; border-radius: 8px; background: var(--open); color: var(--open-ink); font-weight: 600;
  -webkit-box-decoration-break: clone; box-decoration-break: clone; }

input[type=checkbox] { appearance: none; flex: none; position: relative; width: 52px; height: 32px; margin: 0;
  border-radius: 16px; background: var(--muted); cursor: pointer; transition: background .18s; }
input[type=checkbox]::after { content: ""; position: absolute; top: 4px; left: 4px; width: 24px; height: 24px;
  border-radius: 50%; background: #fff; transition: transform .18s; }
input[type=checkbox]:checked { background: var(--good); }
input[type=checkbox]:checked::after { transform: translateX(20px); }
.place .rest { transition: opacity .18s; }
.place:has([type=checkbox]:not(:checked)) .rest { opacity: .35; }

.answer { position: sticky; bottom: 0; display: flex; gap: 12px; flex-wrap: wrap; padding: 18px 0;
  background: var(--paper); border-top: 1px solid var(--line); }
button, a.go { font: inherit; font-size: 17px; font-weight: 650; min-height: 54px; padding: 12px 26px;
  border-radius: 14px; cursor: pointer; border: 0; background: var(--soft); color: var(--ink); }
button.yes { flex: 1; background: var(--act); color: var(--act-ink); }
button.yes { animation: look-first 1s linear backwards; }
@keyframes look-first { 0%, 99% { pointer-events: none; opacity: .35; } 100% { opacity: 1; } }
button:hover { filter: brightness(.94); }
button.yes:hover { filter: opacity(.88); }
button:focus-visible, input:focus-visible, a:focus-visible { outline: 3px solid #2f6bff; outline-offset: 3px; }
.seen { display: flex; align-items: center; gap: 8px; width: 100%; margin: 0; padding: 9px 12px; border-radius: 10px;
  background: var(--open); color: var(--open-ink); font-size: 15px; font-weight: 600; line-height: 1.35; }
.side > .small { padding: 4px 0 40px; }
label.field { display: flex; flex-direction: column; gap: 8px; width: 100%; font-weight: 650; }
form.video { margin: 28px 0 40px; max-width: 580px; }
form.video .film { display: block; width: 100%; max-height: 62vh; border-radius: 14px; background: #000; }
.qr svg { display: block; width: 100%; max-width: 280px; height: auto; border-radius: 12px; }
input[type=text], input[type=password] { font: inherit; min-height: 52px; padding: 10px 14px; border-radius: 12px;
  border: 1.5px solid var(--muted); background: transparent; color: var(--ink); }

.ends { margin: 32px 0; padding: 0; list-style: none; }
.ends li { display: flex; align-items: center; gap: 14px; padding: 18px 0; border-top: 1px solid var(--line); }
.ends li:last-child { border-bottom: 1px solid var(--line); }
.ends .name { flex: 1; min-width: 0; }
.ends .name p { margin: 0; color: var(--muted); }
.ends .name p.paste { margin-top: 10px; padding: 12px 14px; border-radius: 12px; background: var(--soft);
  color: var(--ink); white-space: pre-wrap; overflow-wrap: anywhere; user-select: all; -webkit-user-select: all;
  cursor: text; }
.ends details { margin-top: 8px; font-size: 14px; color: var(--muted); }
.ends summary { cursor: pointer; width: fit-content; min-height: 24px; text-decoration: underline;
  text-underline-offset: 3px; }
.ends details p { margin-top: 6px; overflow-wrap: anywhere; }
.ends a.go { display: inline-flex; align-items: center; min-height: 44px; padding: 8px 18px; border-radius: 12px;
  font-size: 15px; text-decoration: none; }
.sign { display: grid; place-items: center; width: 30px; height: 30px; border-radius: 50%; flex: none;
  background: var(--soft); color: var(--muted); }
.sign .icon { width: 20px; height: 20px; stroke-width: 2.4; }
.sign.done { background: var(--good); color: var(--paper); }
.sign.trouble { background: var(--bad); color: var(--paper); }
.sign.working { background: none; border: 3px solid var(--line); border-top-color: var(--ink);
  animation: turn 1s linear infinite; }
@keyframes turn { to { transform: rotate(1turn); } }

.stage.phones { gap: 12px; padding: 24px 20px; justify-content: safe center; overflow-y: auto;
  scrollbar-width: none; }
.stage.phones .small { overflow-wrap: anywhere; }
.halo { position: absolute; inset: 0; overflow: hidden; pointer-events: none; }
.stage input.pick { position: absolute; width: 1px; height: 1px; margin: 0; opacity: 0; pointer-events: none; }
.switch { position: relative; display: flex; flex-wrap: wrap; justify-content: center; gap: 4px; padding: 4px;
  max-width: 100%; border-radius: 24px; background: rgb(255 255 255 / .14); }
.switch label { display: inline-flex; align-items: center; gap: 8px; min-height: 40px; padding: 6px 16px 6px 8px;
  border-radius: 999px; color: #fff; font-size: 15px; font-weight: 650; cursor: pointer; }
.switch label:hover { background: rgb(255 255 255 / .12); }
.switch .mark { width: 24px; height: 24px; }
.switch .whose { max-width: 14ch; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 500;
  opacity: .8; }
label.bare { position: relative; padding: 6px 14px; border-radius: 999px; background: rgb(255 255 255 / .14);
  color: #fff; font-size: 14px; font-weight: 600; cursor: pointer; }
.stage > #bare:checked ~ label.bare { background: #fff; color: #0c0d10; }
.stage > #bare:focus-visible ~ label.bare { outline: 3px solid #2f6bff; }
.stage > #bare:checked ~ .phone .ui { display: none !important; }
.phone { position: relative; flex: none; height: max(280px, min(calc(100vh - 380px), 640px)); aspect-ratio: 9 / 19;
  max-width: 100%; padding: 9px; border-radius: 46px; background: #000; container-type: inline-size;
  box-shadow: inset 0 0 0 1.5px #3a3c42, 0 28px 80px rgb(0 0 0 / .55); }
.screen { position: relative; display: flex; flex-direction: column; height: 100%; border-radius: 38px;
  overflow: hidden; background: #000; color: #fff; font-size: 3.7cqw;
  line-height: 1.35; }
.screen .bar { display: flex; justify-content: space-between; align-items: center; padding: 3.4cqw 8cqw 1.6cqw;
  font-size: 3.6cqw; font-weight: 650; }
.screen .cell { width: 6.4cqw; height: 3.2cqw; border: .45cqw solid #fff; border-radius: 1cqw; }
.view { position: relative; flex: 1; min-height: 0; }
.view .shot { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; }
.view .shot.fill { object-fit: cover; }
.view .empty { position: absolute; inset: 0; display: grid; place-items: center; padding: 12cqw;
  color: rgb(255 255 255 / .55); text-align: center; }
.nav { display: flex; justify-content: space-around; align-items: center; padding: 2.6cqw 4cqw 4.8cqw; }
.nav .icon { width: 6.6cqw; height: 6.6cqw; stroke-width: 2; }
.nav .add { display: grid; place-items: center; width: 11cqw; height: 7.4cqw; border-radius: 2.2cqw;
  background: #fff; color: #000; }
.ui { display: none; position: absolute; inset: 0; pointer-events: none; transition: opacity .2s;
  text-shadow: 0 1px 3px rgb(0 0 0 / .5); }
.ui::before { content: ""; position: absolute; inset: 55% 0 0;
  background: linear-gradient(transparent, rgb(0 0 0 / .6)); }
.phone:hover .ui, .phone:focus-within .ui { opacity: 0; }
.ui .top { position: absolute; top: 3cqw; left: 0; right: 0; display: flex; justify-content: center; gap: 5cqw;
  padding: 0 5cqw; font-size: 4.3cqw; font-weight: 650; }
.ui .top span { opacity: .65; }
.ui.reels .top, .ui.other .top { justify-content: flex-start; font-size: 5.6cqw; }
.ui .rail { position: absolute; right: 2.6cqw; bottom: 9cqw; display: flex; flex-direction: column;
  align-items: center; gap: 4.6cqw; }
.ui .rail .icon { width: 8.6cqw; height: 8.6cqw; stroke-width: 1.9; filter: drop-shadow(0 1px 2px rgb(0 0 0 / .4)); }
.ui .face { display: grid; place-items: center; flex: none; width: 10cqw; height: 10cqw; border-radius: 50%;
  background: #4a4e58; border: .5cqw solid #fff; font-size: 4.4cqw; font-weight: 700; text-shadow: none; }
.ui .byline .face { width: 7.6cqw; height: 7.6cqw; border: 0; font-size: 3.4cqw; }
.ui .foot { position: absolute; left: 4cqw; right: 17cqw; bottom: 4.6cqw; display: flex; flex-direction: column;
  gap: 1.6cqw; }
.ui .byline { display: flex; align-items: center; gap: 2.2cqw; min-width: 0; }
.ui .who { min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; font-weight: 700; }
.ui .words { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden;
  white-space: pre-line; }
.ui.reels .words { -webkit-line-clamp: 1; }
.ui .tune { display: flex; align-items: center; gap: 1.6cqw; overflow: hidden; white-space: nowrap;
  font-size: 3.3cqw; }
.ui .tune span { overflow: hidden; text-overflow: ellipsis; }
.ui .tune .icon { width: 3.8cqw; height: 3.8cqw; }
.ui .follow { flex: none; padding: .8cqw 2.6cqw; border: .3cqw solid rgb(255 255 255 / .85); border-radius: 2cqw;
  font-size: 3.3cqw; font-weight: 650; }
.ui.shorts .follow { border: 0; border-radius: 999px; background: #fff; color: #0f0f0f; text-shadow: none; }
.says { position: relative; display: none; flex-wrap: wrap; justify-content: center; gap: 6px; margin: 0; padding: 0;
  list-style: none; }
.says li { display: inline-flex; align-items: center; gap: 6px; padding: 5px 11px 5px 9px; border-radius: 9px;
  background: rgb(255 255 255 / .14); color: #fff; font-size: 14px; font-weight: 600; }
.says li.open { background: var(--open); color: var(--open-ink); }
.says .icon { width: 16px; height: 16px; }
.says li.on { background: none; padding-left: 0; }
.says .mark { width: 18px; height: 18px; }

@media (max-width: 820px) {
  main.review { display: block; padding: 0; }
  .stage { position: relative; top: 0; height: 46vh; min-height: 280px; padding: 20px; gap: 10px; border-radius: 0; }
  .stage .film { max-height: calc(46vh - 40px); border-radius: 14px; }
  .stage p { display: none; }
  .side { position: relative; margin-top: -22px; padding: 28px 20px 0; border-radius: 22px 22px 0 0;
    background: var(--paper); }
  h1 { font-size: 28px; }
  .stage.phones { height: auto; min-height: 0; padding: 20px 16px 44px; }
  .phone { height: min(72vh, 640px); }
}
@media (prefers-reduced-motion: reduce) { * { transition: none !important; }
  .sign.working { animation-duration: 4s; } }
"""
        + _PICKED,
    )
    .replace("@LIGHT@", LIGHT)
    .replace("@DARK@", DARK)
)
