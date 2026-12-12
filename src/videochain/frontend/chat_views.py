"""The screens inside the chat (MCP Apps): the post card and the dashboard, as one small HTML document the chat app
shows in a sandboxed frame beside a tool's answer.

The look is the approval page's (`page_look`): black and white, the networks' marks, facts in soft chips. Unlike
the page it needs a little script, because the chat app hands the data over by message (JSON-RPC over
`postMessage`, the MCP Apps protocol). The script only draws: every value goes in as text, never as markup, and
it asks for nothing but opening a link and, from the card, sending one sentence to the chat as the person.
Nothing in it approves: the approval stays where only the person answers.

Nothing from the internet: the style, the marks and the script travel inside the document, so it works under
the strictest content policy a chat app sets."""

from __future__ import annotations

import json
import re

from .page_look import _LINES, NETWORK_MARKS

MIME_TYPE = "text/html;profile=mcp-app"  # what the MCP Apps extension asks of a view
PROTOCOL = "2026-01-26"  # the MCP Apps version the script speaks
POST_CARD = "ui://video-chain/post-card"
DASHBOARD = "ui://video-chain/dashboard"
VIEWS = {POST_CARD: "post", DASHBOARD: "dashboard"}
LOOKS_RIGHT = "I checked the preview and it looks right. Please ask me to approve it."


def _squeeze(text: str) -> str:
    return re.sub(r"\s*\n\s*", "\n", text).strip()


def view_document(uri: str) -> str:
    """The whole document for one view. Which view it draws comes from the data, so the two only differ in
    what they show before the data arrives."""
    view = VIEWS[uri]
    marks = {name.lower(): shape for name, shape in NETWORK_MARKS.items()}
    setup = json.dumps({"view": view, "marks": marks, "icons": _LINES, "protocol": PROTOCOL, "looksRight": LOOKS_RIGHT})
    setup = setup.replace("</", "<\\/")  # nothing in it can close the script early
    waiting = "Loading the post" if view == "post" else "Loading your posts"
    return (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>video-chain</title><style>{_squeeze(_STYLE)}</style></head>\n"
        f'<body><main id="view" aria-live="polite"><p class="small">{waiting}…</p></main>'
        f'<script type="application/json" id="setup">{setup}</script>'
        f"<script>{_squeeze(_SCRIPT)}</script></body></html>\n"
    )


_STYLE = """
:root { color-scheme: light dark; --ink: #0c0d10; --paper: #ffffff; --soft: #f2f3f5; --muted: #5c626d;
  --line: #e2e4e9; --act: #0c0d10; --act-ink: #ffffff; --open: #ffe9b8; --open-ink: #583b00; --good: #12804a;
  --bad: #b3261e; --stage: #17181c; }
:root[data-theme=dark] { --ink: #f3f4f6; --paper: #131418; --soft: #1f2127; --muted: #a3a9b5; --line: #2c2f37;
  --act: #ffffff; --act-ink: #0c0d10; --open: #4d3a10; --open-ink: #ffe0a0; --good: #57d393; --bad: #ff8f86;
  --stage: #08090b; }
@media (prefers-color-scheme: dark) { :root:not([data-theme=light]) { --ink: #f3f4f6; --paper: #131418;
  --soft: #1f2127; --muted: #a3a9b5; --line: #2c2f37; --act: #ffffff; --act-ink: #0c0d10; --open: #4d3a10;
  --open-ink: #ffe0a0; --good: #57d393; --bad: #ff8f86; --stage: #08090b; } }
* { box-sizing: border-box; }
html, body { margin: 0; background: transparent; }
body { color: var(--ink); overflow-wrap: break-word; font: 15px/1.5 var(--font-sans, "Segoe UI Variable Text",
  "Segoe UI", system-ui, -apple-system, Roboto, sans-serif); }
main { padding: 4px 2px 8px; }
p { margin: 0 0 8px; }
svg { flex: none; }
.mark { width: 28px; height: 28px; }
.icon { width: 16px; height: 16px; fill: none; stroke: currentColor; stroke-width: 1.9; stroke-linecap: round;
  stroke-linejoin: round; }
.small { color: var(--muted); font-size: 13px; margin: 0; }
h2 { margin: 0; font-size: 17px; line-height: 1.3; font-weight: 650; letter-spacing: -0.01em; }

.top { display: flex; gap: 14px; align-items: center; margin-bottom: 10px; }
.still { width: 72px; aspect-ratio: 9 / 16; flex: none; border-radius: 12px; background: var(--stage);
  object-fit: cover; display: grid; place-items: center; color: #fff; }
.still.plain .icon { width: 22px; height: 22px; opacity: .7; }
.top .name { flex: 1; min-width: 0; }

.place { padding: 14px 0 12px; border-top: 1px solid var(--line); }
.head { display: flex; align-items: center; gap: 10px; }
.head .name { flex: 1; min-width: 0; }
.head .network { display: block; font-weight: 650; }
.facts { display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0; padding: 0; list-style: none; }
.facts li { display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px 4px 8px; border-radius: 9px;
  background: var(--soft); font-size: 13px; font-weight: 600; }
.facts li.open { background: var(--open); color: var(--open-ink); }
.post .title { font-weight: 650; margin-bottom: 2px; }
.post .text { white-space: pre-wrap; }
.post .tags { color: var(--muted); }
.problem { color: var(--bad); font-weight: 600; font-size: 14px; margin: 6px 0 0; }

.state { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; font-weight: 600; color: var(--muted);
  white-space: nowrap; }
.sign { display: grid; place-items: center; width: 22px; height: 22px; border-radius: 50%; flex: none;
  background: var(--soft); color: var(--muted); }
.sign .icon { width: 14px; height: 14px; stroke-width: 2.6; }
.sign.posted { background: var(--good); color: var(--paper); }
.sign.needs { background: var(--open); color: var(--open-ink); }
.sign.going { background: none; border: 2.5px solid var(--line); border-top-color: var(--ink);
  animation: turn 1s linear infinite; }
@keyframes turn { to { transform: rotate(1turn); } }

button { font: inherit; font-weight: 650; min-height: 40px; padding: 8px 16px; border-radius: 12px; cursor: pointer;
  border: 0; background: var(--soft); color: var(--ink); }
button.yes { width: 100%; min-height: 46px; margin-top: 12px; background: var(--act); color: var(--act-ink); }
button.link { min-height: 32px; padding: 4px 12px; border-radius: 9px; font-size: 13px; }
button:hover { filter: brightness(.94); }
button:focus-visible { outline: 3px solid #2f6bff; outline-offset: 2px; }
button:disabled { opacity: .5; cursor: default; }

.tiles { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-bottom: 14px; }
.tile { padding: 10px 12px; border-radius: 12px; background: var(--soft); }
.tile b { display: block; font-size: 24px; line-height: 1.1; font-weight: 650; }
.tile span { color: var(--muted); font-size: 13px; font-weight: 600; }
.tile.needs.some { background: var(--open); color: var(--open-ink); }
.tile.needs.some span { color: inherit; }
.video { padding: 12px 0 6px; border-top: 1px solid var(--line); }
.video h2 { font-size: 15px; margin-bottom: 4px; }
.row { display: flex; align-items: center; gap: 10px; padding: 6px 0; }
.row .mark { width: 22px; height: 22px; }
.row .name { flex: 1; min-width: 0; }
.row .name p { margin: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
@media (max-width: 420px) { .row { flex-wrap: wrap; } .row .state { margin-left: 32px; } }
@media (prefers-reduced-motion: reduce) { .sign.going { animation-duration: 4s; } }
"""

# The MCP Apps handshake without the SDK, so nothing has to be fetched or bundled: ask `ui/initialize`, say
# `ui/notifications/initialized`, then draw each `ui/notifications/tool-result`. The size goes back to the chat
# app as it changes, and links open through it, since the frame cannot navigate.
_SCRIPT = r"""
(() => {
const setup = JSON.parse(document.getElementById("setup").textContent);
const root = document.getElementById("view");
const SVG = 'aria-hidden="true" focusable="false"';
let next = 1;
const waiting = new Map();

function send(message) { window.parent.postMessage({ jsonrpc: "2.0", ...message }, "*"); }
function request(method, params) {
  const id = next++;
  send({ id, method, params });
  return new Promise((resolve, reject) => waiting.set(id, { resolve, reject }));
}
function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}
function mark(platform) {
  const shape = setup.marks[platform];
  if (!shape) return el("span");
  const box = el("span"); box.innerHTML = `<svg class=mark viewBox="0 0 24 24" ${SVG}>${shape}</svg>`;
  return box.firstChild;
}
function icon(name) {
  const box = el("span"); box.innerHTML = `<svg class=icon viewBox="0 0 24 24" ${SVG}>${setup.icons[name]}</svg>`;
  return box.firstChild;
}
const SIGN = { posted: "done", needs: "trouble", going: null, stopped: "skipped" };
function state(group, words) {
  const box = el("span", "state");
  const sign = el("span", `sign ${group}`);
  if (SIGN[group]) sign.append(icon(SIGN[group]));
  box.append(sign, el("span", "", words));
  return box;
}
function linkButton(url, words) {
  const button = el("button", "link", words);
  button.type = "button";
  button.addEventListener("click", () => request("ui/open-link", { url }).catch(() => {}));
  return button;
}
function fact(name, words, open) {
  const li = el("li", open ? "open" : "");
  li.append(icon(name), el("span", "", words));
  return li;
}

function drawPost(data, meta) {
  const top = el("div", "top");
  const picture = meta && meta["videochain/still"];
  if (picture && String(picture).startsWith("data:image/jpeg;base64,")) {
    const img = el("img", "still"); img.alt = ""; img.src = picture; top.append(img);
  } else {
    const plain = el("div", "still plain"); plain.append(icon("time")); top.append(plain);
  }
  const name = el("div", "name");
  const many = data.posts.length === 1 ? "1 network" : `${data.posts.length} networks`;
  name.append(el("h2", "", data.video), el("p", "small", `Preview of what goes out on ${many}`));
  top.append(name);
  root.append(top);
  let blocked = 0;
  for (const p of data.posts) {
    const place = el("section", p.target === data.asked ? "place asked" : "place");
    const head = el("div", "head");
    const who = el("div", "name");
    who.append(el("span", "network", p.network), el("span", "small", p.account));
    head.append(mark(p.platform), who, state(p.group, p.state));
    place.append(head);
    const facts = el("ul", "facts");
    facts.append(fact(p.public ? "everyone" : "lock", p.who, p.public));
    facts.append(fact("time", p.when, false));
    if (p.muted) facts.append(fact("muted", "Sound removed", false));
    place.append(facts);
    const post = el("div", "post");
    if (p.title) post.append(el("div", "title", p.title));
    if (p.text) post.append(el("div", "text", p.text));
    if (p.tags && p.tags.length) post.append(el("div", "tags", p.tags.map((t) => "#" + t).join(" ")));
    place.append(post);
    for (const problem of p.problems || []) place.append(el("p", "problem", problem));
    if (p.link) place.append(linkButton(p.link, `Open on ${p.network}`));
    if (p.problems && p.problems.length) blocked += 1;
    root.append(place);
  }
  const drafted = data.posts.filter((p) => p.drafted).length;
  if (drafted && !blocked) {
    const yes = el("button", "yes", "Looks right, ask me to approve");
    yes.type = "button";
    yes.addEventListener("click", () => {
      yes.disabled = true;
      const failed = () => { yes.disabled = false; yes.textContent = "Say it in the chat instead"; };
      request("ui/message", { role: "user", content: [{ type: "text", text: setup.looksRight }] })
        .then((said) => { if (said && said.isError) failed(); else yes.textContent = "Sent to the chat"; })
        .catch(failed);
    });
    root.append(yes);
    root.append(el("p", "small", "You approve on the approval page or card, not here."));
  }
}

function drawDashboard(data) {
  const tiles = el("div", "tiles");
  for (const [key, words] of [["needs", "Need you"], ["going", "On their way"], ["posted", "Posted"]]) {
    const n = data.counts[key] || 0;
    const tile = el("div", `tile ${key}${n ? " some" : ""}`);
    tile.append(el("b", "", n), el("span", "", words));
    tiles.append(tile);
  }
  root.append(tiles);
  if (!data.videos.length) { root.append(el("p", "small", "No posts yet. Ask in the chat to post a video.")); return; }
  for (const v of data.videos) {
    const box = el("section", "video");
    box.append(el("h2", "", v.video));
    for (const t of v.targets) {
      const row = el("div", "row");
      const name = el("div", "name");
      name.append(el("p", "", t.title || t.network));
      name.append(el("p", "small", t.when ? `${t.network} · ${t.when}` : t.network));
      row.append(mark(t.platform), name, state(t.group, t.state));
      if (t.link) row.append(linkButton(t.link, "Open"));
      box.append(row);
    }
    root.append(box);
  }
}

function draw(result) {
  const data = result && result.structuredContent;
  root.replaceChildren();
  if (!data || (data.view !== "post" && data.view !== "dashboard")) {
    const said = (result && result.content || []).filter((c) => c.type === "text").map((c) => c.text).join("\n");
    root.append(el("p", "small", said || "Nothing to show."));
    return;
  }
  if (data.view === "post") drawPost(data, result._meta); else drawDashboard(data);
}

function theme(context) {
  if (!context) return;
  if (context.theme === "dark" || context.theme === "light") document.documentElement.dataset.theme = context.theme;
  const font = context.styles && context.styles.variables && context.styles.variables["--font-sans"];
  if (font) document.documentElement.style.setProperty("--font-sans", font);
}

window.addEventListener("message", (event) => {
  if (event.source !== window.parent) return;
  const m = event.data;
  if (!m || m.jsonrpc !== "2.0") return;
  if (m.id !== undefined && !m.method) {
    const w = waiting.get(m.id);
    if (w) { waiting.delete(m.id); m.error ? w.reject(m.error) : w.resolve(m.result); }
    return;
  }
  if (m.method === "ui/notifications/tool-result") draw(m.params);
  else if (m.method === "ui/notifications/host-context-changed") theme(m.params);
  else if (m.method === "ui/resource-teardown") send({ id: m.id, result: {} });
  else if (m.method === "ping") send({ id: m.id, result: {} });
  else if (m.id !== undefined) send({ id: m.id, error: { code: -32601, message: "Method not found" } });
});

let size = "";
new ResizeObserver(() => {
  const now = `${Math.ceil(document.documentElement.scrollWidth)}x${Math.ceil(document.documentElement.scrollHeight)}`;
  if (now === size) return;
  size = now;
  const [width, height] = now.split("x").map(Number);
  send({ method: "ui/notifications/size-changed", params: { width, height } });
}).observe(document.documentElement);

request("ui/initialize", {
  appInfo: { name: "video-chain", version: "1" },
  appCapabilities: { availableDisplayModes: ["inline"] },
  protocolVersion: setup.protocol,
}).then((result) => {
  theme(result && result.hostContext);
  send({ method: "ui/notifications/initialized" });
}).catch(() => {});
})();
"""
