# video-chain

video-chain publishes one finished video to your own YouTube, Instagram and TikTok accounts, from the chat
app or AI agent you already use. Nothing goes out until you have seen the exact post and approved it, and
each post goes out once.

It runs on your own computer and talks to each network through its official API. There is no video-chain
server and no video-chain account.

```mermaid
flowchart LR
    V["Your finished video"] --> A["Your AI agent<br>with video-chain"]
    A --> P{"You approve<br>the exact post"}
    P -- Approve --> Y["YouTube"]
    P -- Approve --> I["Instagram"]
    P -- Approve --> T["TikTok"]
    P -- Not now --> N["Nothing is published"]
```

You say "publish this video on YouTube and TikTok". The agent adds the video, writes a title and caption
for each network, and shows you what it wrote. You approve each post yourself. Then video-chain uploads the
video and reads the post back from the network to check that it matches what you approved.

## Get started in 3 steps

This is the way with no terminal: the desktop extension for Claude Desktop, on Windows or on a Mac
with Apple silicon (M1 or newer) and macOS 14 or newer.

1. **Download** the extension:
   [video-chain.mcpb](https://github.com/moisesvivass/video-chain/releases/latest/download/video-chain.mcpb).
   That link always gives the newest version.
2. **Install it.** In Claude Desktop, open **Settings > Extensions**. If your Settings has no Extensions row,
   open **Settings > Desktop app** and press **Manage** next to Extensions. Drag the file onto that page and
   press **Install**.
3. **Ask in a new chat:** "Set up video-chain". A setup page opens in your browser: for each network it walks
   you through getting its keys, takes them, and connects your account. The keys never go into the chat.

You need no Python and no other install for these three steps. The first start downloads what the extension
needs, so keep the internet on and give it a few minutes.

Before your first post you also need **your own developer app on each network** you post to. This is the slow
part. You do it once per network, and the table below says how long each takes.

The full walk-through is [docs/setup/desktop-extension.md](docs/setup/desktop-extension.md). Start with
YouTube alone: it is the shortest setup and has the fewest limits.

## Works with

video-chain is an MCP server. MCP is an open standard, so the same tools work in many apps.

| App | How you add it | Guide |
|---|---|---|
| Claude Desktop (Windows, Mac) | The desktop extension, `video-chain.mcpb`. No terminal. | [docs/agents/claude-desktop.md](docs/agents/claude-desktop.md) |
| Claude Code | A plugin: `/plugin install video-chain --marketplace moisesvivass/video-chain` | [docs/agents/claude-code.md](docs/agents/claude-code.md) |
| ChatGPT desktop | A local MCP server you add in its settings | [docs/agents/chatgpt.md](docs/agents/chatgpt.md) |
| Gemini CLI | A local MCP server in its settings file | [docs/agents/gemini-cli.md](docs/agents/gemini-cli.md) |
| Cursor | A local MCP server in its settings | [docs/agents/cursor.md](docs/agents/cursor.md) |
| Codex | A local MCP server in its settings file | [docs/agents/codex.md](docs/agents/codex.md) |
| Cloud agents (Grok, Meta Muse and others) | HTTP mode, protected by a key you create for each agent | [docs/agents/remote-agents.md](docs/agents/remote-agents.md), [docs/agents/http-mode.md](docs/agents/http-mode.md) |

All the agent guides are listed in [docs/agents/README.md](docs/agents/README.md). Only the Claude Desktop
row needs no terminal. The other rows ask you to type a command or edit a settings file.

## What you get on each network

Each network has its own rules for a personal developer app. These are the rules today, not the ones we
would like.

| Network | Setup time | What you need | What happens after you post | The catch |
|---|---|---|---|---|
| **YouTube** | About 20 minutes | A Google account with a YouTube channel, and a free Google Cloud project of your own | The video is private unless you ask for public or unlisted. Public works from your own unverified project: YouTube lifted that lock on Nov 2 2026. YouTube can also schedule the video itself. | In Google's console you must press **Publish app**. If the app stays in **Testing**, Google ends your sign-in every 7 days. One project can upload 100 videos a day. |
| **Instagram** | About 30 minutes, plus the account chores if you have a personal account | An Instagram professional account (Business or Creator), linked to a Facebook Page, and a Meta developer app | The Reel is public at once. Instagram has no private posts. | You need the Facebook Page even if you never use it. You connect again every 90 days. Not confirmed yet: whether people with no role on your Meta app can see a Reel posted while the app is in development mode. |
| **TikTok** | About 30 minutes, plus a small website with terms and privacy pages | A TikTok account and a TikTok developer app | The post arrives private. Only you see it, under the lock tab on your profile. | It stays private until TikTok audits your app, and your TikTok account must be set to private while you post. TikTok's audit is for apps made for many people, not for a personal tool. video-chain refuses a public TikTok post before you approve it. Treat TikTok as a test for now. |

The setup guides: [YouTube](docs/setup/youtube.md), [Instagram](docs/setup/meta.md),
[TikTok](docs/setup/tiktok.md). Setting up all three takes two to three hours in total, done once.

Why you create your own apps instead of sharing one of ours is explained in
[decision 0005](docs/decisions/0005-bring-your-own-apps.md). In short: a shared app would hold everyone's
access in one place, and one person's mistake could get it banned for everyone.

## How approval works

Before anything is published, video-chain shows you the exact post: the video, the account, the title, the
text, who can see it and when it goes out. Only you can approve it. The AI cannot.

You see it on **an approval page in your browser**. It opens on this computer, at an address that starts with
`http://127.0.0.1`, and shows the video and the post, with two buttons: **Post now** and **Not now**.
Post now is your approval: there is nothing else to confirm. It waits an hour; after that, ask for it again.

The approval covers that exact version. If the video, the text, the account, the visibility or the time
changes afterwards, the approval is cancelled and you are asked again. An approval also runs out: after a
week, or a day after the post's scheduled time if that is later.

From a terminal, `videochain approve TARGET` does the same thing with a short code you type back.
The reasons are in [decision 0006](docs/decisions/0006-approval-in-chat-or-browser.md).

## Privacy in brief

- video-chain runs on your computer. It sends no usage data anywhere and never updates itself.
- Your video goes only to the networks you choose, through their official APIs.
- Your sign-ins and app secrets are kept in your computer's password store (Windows Credential Manager or the
  macOS Keychain). They never go into the chat, so the AI never sees them.
- What your chat app or AI agent does with your conversation is covered by that app's own privacy policy.

The full statement is [PRIVACY.md](PRIVACY.md). How your keys and approvals are protected is in
[SECURITY.md](SECURITY.md).

## Troubleshooting

[docs/troubleshooting.md](docs/troubleshooting.md) lists what can go wrong, why, and what to do: the
extension does not install, YouTube asks you to sign in again every week, a TikTok post is not visible, no
approval page opened, and more.

## What has been tested

| Network | State |
|---|---|
| `local` (a folder on your computer) | Works. Used to try the whole flow without any account. |
| YouTube | Works. Tested end to end with a real channel: connect, approve, upload, verify. |
| Instagram | Works. Tested end to end with a test account: connect, approve, publish a Reel, verify. |
| TikTok | Works in TikTok's Sandbox with a test account: private posts only until TikTok audits the app. |
| Facebook | Built and tested against simulated APIs, not yet with real accounts. Command line only. |
| Pinterest | Built and tested against simulated APIs. Set aside for now: Pinterest allows no video Pin, even a private one, before its Standard access review. Command line only. |

Those runs used the command line. The desktop extension has not been followed from start to finish in
Claude Desktop with a real account yet. The plan, and the reasons for its order, are in
[docs/roadmap.md](docs/roadmap.md).

## What video-chain promises

**Nothing is published without your approval of that exact version.** The approval is tied to a fingerprint
of the file, the text, the account, the visibility and the time.

**A video is never uploaded twice by accident.** Before an upload starts, video-chain records that it is
about to try. If something fails at a moment where it cannot tell whether the post went out, the target
becomes *uncertain* and waits for you. It never retries on a guess.

**Your keys stay in your computer's password store.** They never go in the settings file, on the command
line where your shell would remember them, or in an error message or a log.

**Every step is written down.** Each target keeps its full history, and that history cannot be edited.

---

## Use it from the terminal

Everything above also works from a command line, without any AI. This part is for people who are
comfortable with a terminal, and for scripts.

### How it works

Each video goes through five steps. You can stop between any two of them.

1. **Add.** You point the chain at a finished video and say where it should go, for example YouTube and
   TikTok. The chain checks the file and creates one *target* for each platform. A target is simply "this
   video on that platform". Each target moves through the steps on its own, so a problem on TikTok never
   holds back YouTube.
2. **Draft.** The chain writes a title and caption for each target, within that platform's limits. By
   default the draft is the notes you gave when adding the video. If you turn on an AI writer, it writes a
   draft suited to each platform from your notes and a few still frames of the video.
3. **Approve.** You read exactly what will be published: the file, the account, the text, the visibility
   and the time. In a terminal, you type back a short code that the screen shows you. From an agent, you
   answer the approval page (see [How approval works](#how-approval-works)).
4. **Publish.** The chain uploads the video. If your computer crashes or the connection drops halfway, the
   next run continues the same upload instead of starting a new one, so you never end up with the video
   posted twice. When the chain cannot tell whether a post went out, it stops and asks you to look, rather
   than guessing.
5. **Verify.** A little later the chain reads the post back from the platform and compares it with what you
   approved. If someone changed it in the meantime, the chain tells you. A post the platform will not show
   back, such as a private TikTok post, is marked *live, not checked* instead of verified.

An agent that may run any command on your computer could type the terminal approval code itself, so read
[what the approval stops](SECURITY.md) before you give an agent that much.

### Try it in five minutes, with no accounts

You need Python 3.12 or newer and [uv](https://docs.astral.sh/uv/), a tool that installs Python projects.

```
git clone https://github.com/moisesvivass/video-chain
cd video-chain
uv sync
uv run videochain init --timezone America/Toronto
uv run videochain doctor
```

`init` creates your settings file and prints where it is. `doctor` checks that your settings and your
computer's password store are in order, and tells you how to fix whatever is not.

Run every `uv run videochain` command from inside the `video-chain` folder. From anywhere else, uv answers
"program not found".

If you have no video at hand, this makes an 8-second vertical test clip:

```
uv run python scripts/make_clip.py test.mp4
```

Then take it through the five steps, publishing to the `local` platform:

```
uv run videochain add test.mp4 --to local --notes "My first test"
uv run videochain draft 1
uv run videochain show 1
uv run videochain approve 1
uv run videochain publish 1
uv run videochain status
```

The `local` platform publishes into a folder on your computer instead of a website. Each video lands there
with a small JSON file beside it that holds the title and caption. Nothing leaves your computer, yet it is
the same flow the real platforms use. The folder is called `exports`, inside your settings folder.

To keep everything somewhere else, set the `VIDEOCHAIN_HOME` environment variable to another folder before
running any command. That folder must not be one that git would upload. The chain checks this for you.

### Connect a real platform

Each platform needs a developer app of your own.

| Platform | Guide | Can schedule a post itself | Good to know |
|---|---|---|---|
| YouTube | [docs/setup/youtube.md](docs/setup/youtube.md) | Yes | 100 uploads a day per developer app |
| Instagram | [docs/setup/meta.md](docs/setup/meta.md) | No, the chain waits | Needs a professional account linked to a Facebook Page |
| Facebook Page | [docs/setup/meta.md](docs/setup/meta.md) | Yes, from 10 minutes to 29 days ahead | Reels of 3 to 90 seconds |
| TikTok | [docs/setup/tiktok.md](docs/setup/tiktok.md) | No, the chain waits | Posts stay private until TikTok audits your app |
| Pinterest | [docs/setup/pinterest.md](docs/setup/pinterest.md) | No, the chain waits | No video Pins until Pinterest grants Standard access |

Each guide ends the same way for the command line. You turn the platform on in your settings file, run
`uv run videochain connect <platform>`, sign in through the browser window that opens, and check the result
with `uv run videochain doctor`. The secret keys you paste go into your operating system's password store
(Windows Credential Manager, macOS Keychain, or the Linux keyring), never into the settings file.

### Letting an AI write the drafts

This is optional. Without it, your own notes become the first draft for every platform, and you edit from
there. When an agent drives video-chain, the agent can write the titles and captions itself, so you do not
need this.

The chain has one AI writer built in today, which uses Claude, Anthropic's model. Run
`uv run videochain connect claude` to store your Anthropic API key, then set `writer = "claude"` in your
settings file. Each video costs one small request, and the chain limits both the size of each request and
the number of AI calls per day. The guide is [docs/setup/anthropic.md](docs/setup/anthropic.md).

The writer is a separate piece of the code, so other models can be added without touching the rest.
Writers for OpenAI and Gemini, and one for a model running on your own computer through Ollama (free, and
nothing leaves your machine), are on the [roadmap](docs/roadmap.md).

### The MCP server

`videochain-mcp` is the server every app in [Works with](#works-with) talks to. From a copy of this
repository, an agent starts it with:

```
uv --directory PATH/TO/video-chain run videochain-mcp --home PATH/TO/SETTINGS
```

Each guide in [docs/agents/](docs/agents/README.md) shows where that line goes for its app. For agents that
run in the cloud, `videochain-mcp --http` serves the same tools on this computer (`127.0.0.1`), protected by
a key for each agent that you make with `videochain agents add NAME`: see [docs/agents/http-mode.md](docs/agents/http-mode.md).

The agent gets these tools: `agenda`, `setup`, `connect`, `status`, `show`, `videos`, `add`, `edit`, `approve`,
`publish`, `tick`, `resolve`, `accept`, `retry` and `cancel`. The decisions stay with you:

- **Approving.** The `approve` tool opens one approval page in your browser, with the exact post for each
  network. Switch a network off to leave it out. Start the
  server with `--approval-cards` to answer on a card in the chat instead, in an app you trust to wait for you
  ([what that rests on](SECURITY.md)). Nothing you have not approved is published.
- **Settling an uncertain post** (`resolve`) and **keeping a changed one** (`accept`) open a page in your
  browser that asks you. You look at the network yourself, then answer there. The agent cannot answer.

The agent never sees your keys. With the desktop extension you type them into its settings form. From the
command line you paste them into `videochain connect`. The `connect` tool only opens the sign-in page in
your browser.

### Settings for each network

Each network has a few settings of its own, such as YouTube's "made for kids" declaration or the Pinterest
board a Pin goes on. Set the ones you always use in your settings file, under the network's name:

```toml
[platforms.youtube.options]
synthetic_media = true
```

For one video, add `--option` with the network's name in front:

```
uv run videochain add video.mp4 --to youtube,pinterest --option pinterest.board_id=1234567890
```

These settings are shown on the review screen and are part of what you approve, so changing one later
(`uv run videochain edit TARGET --option name=value`) asks for a new approval. A name the network does not
know is refused instead of being quietly ignored. Each setup guide lists its network's settings.

### Scheduling a post

Add `--at` with a date and time in your own timezone:

```
uv run videochain add video.mp4 --to youtube --at "2026-12-20 18:00" --visibility public
```

YouTube and Facebook accept the time themselves. The chain uploads the video now, and the platform
publishes it at that moment, even if your computer is off by then. A scheduled YouTube video goes public
at its time, so it needs `--visibility public`.

Instagram, TikTok and Pinterest cannot schedule through their APIs. For them the target waits on your
computer. From a chat app, video-chain sends it at its time while that app is open. From the command line, `uv run videochain tick` publishes it once the time has come. To make that automatic, have
your system run `tick` every few minutes (Task Scheduler on Windows, cron or launchd on macOS and Linux).
For those platforms the computer has to be on at the scheduled time.

### Videos you already published

`uv run videochain catalog` lists your recent posts on each connected platform, groups the ones that are
the same video (it compares their length), and shows where each video is still missing.

To re-publish an old video, the best source is your *master*: the full-quality file you exported from your
editor. Set `masters_dir` in your settings to the folder that holds them, and the catalog names the master
for each video. Then add it like any other video, to the platforms where it is missing.

If you no longer have the master, `uv run videochain fetch instagram POST_ID` downloads the copy Instagram
holds. That copy is usually lower quality, and Instagram returns no file at all for videos with licensed
music, so treat it as a last resort.

### All the commands

| Command | What it does |
|---|---|
| `init` | Creates a settings file to start from |
| `doctor` | Checks your settings, the password store and each platform, and says how to fix what is missing |
| `connect NAME` | Connects a platform account, or stores your Anthropic key |
| `add VIDEO --to a,b` | Adds a finished video and the platforms it goes to. Options: `--at`, `--visibility`, `--mute`, `--notes`, `--option` |
| `draft POST` | Writes the first drafts for a video. A text already written is kept: `edit` changes it |
| `edit TARGET` | Changes the title, text, tags, visibility or time, and cancels any approval |
| `cancel TARGET` | Stops a target that has not gone out yet. Add the video again to start it over |
| `retry TARGET` | Tries a failed target again, unchanged, after you fix what failed; approve it again |
| `show TARGET` | Shows one target: its draft, its settings and its history |
| `approve TARGET` | Shows exactly what will be published and asks you to approve it |
| `publish TARGET` | Publishes an approved target now, or queues it for its time. For a target already in progress, takes its next step |
| `tick` | Does everything that is due: queued posts, interrupted uploads, checks |
| `resolve TARGET` | Settles an uncertain target, once you have looked at the platform yourself |
| `accept TARGET` | Accepts a published post that differs from what you approved |
| `status` | Lists every video and where it stands on each platform |
| `catalog` | Lists your recent posts on each platform, matched to your masters |
| `fetch PLATFORM POST_ID` | Downloads one of your own posts when you have no master |
| `agents` | Adds, lists or revokes the keys that let a cloud agent in through HTTP mode |

`uv run videochain COMMAND --help` explains the options of any command.

### Working on the code

```
uv sync --locked
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest -q
```

The tests take about two minutes and need nothing else installed. Every change to `main` goes through a pull
request. Continuous integration runs the tests on Windows, macOS and Linux, scans the history for leaked keys, and checks the dependencies for known vulnerabilities.

[docs/architecture.md](docs/architecture.md) explains how the code is built and why,
[docs/decisions/](docs/decisions/) records the choices that shaped it, and [TESTING.md](TESTING.md) is a
step-by-step plan to test it yourself. If you are a coding agent, read [AGENTS.md](AGENTS.md) first.

## Author

**Moises Vivas** — Data and analytics tools · Python · SQL · React · AI-assisted development · Toronto, Canada

- GitHub: [github.com/moisesvivass](https://github.com/moisesvivass)
- LinkedIn: [linkedin.com/in/moisesvivas](https://linkedin.com/in/moisesvivas)

MIT licensed. See [LICENSE](LICENSE).
