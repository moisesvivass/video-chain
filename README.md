# video-chain

You finished a video and you want it on YouTube, Instagram, TikTok, Facebook or Pinterest. Usually that
means opening each app, uploading the same file again, and writing a slightly different caption every time.
video-chain does that work for you from your own computer, and it never publishes anything you have not
seen and approved.

It talks to each platform through its official API, using developer keys that you create and that stay on
your machine. It writes a first draft of the title and caption for each platform, from your own notes or
with an AI model if you turn that on. It shows you exactly what will be published, waits for your approval, then
uploads the video and reads the post back from the platform to confirm it matches what you approved.

## Where it stands today

This is a young project, so here is which parts have been tried on real accounts:

| Platform | State |
|---|---|
| `local` (a folder on your computer) | Works. Used to try the whole flow without any account. |
| YouTube | Works. Tested end to end with a real channel: connect, approve, upload, verify. |
| Instagram | Works. Tested end to end with a test account: connect, approve, publish a Reel, verify. |
| TikTok | Works in TikTok's Sandbox with a test account: private posts only until TikTok audits the app. |
| Facebook | Built and tested against simulated APIs, not yet with real accounts. |
| Pinterest | Built and tested against simulated APIs. Set aside for now: Pinterest allows no video Pin, even a private one, before its Standard access review. |

You can also hand the work to an agent such as Claude Code, Codex or Gemini CLI through the chain's MCP
server: say "publish this video on my networks" and it adds, drafts and publishes, while you still approve
each post yourself. See [Publish from an agent](#publish-from-an-agent-mcp). The plan, and the reasons for
its order, are in [docs/roadmap.md](docs/roadmap.md).

## How it works

Each video goes through five steps. You start each one with a short command, and you can stop between any
two of them.

1. **Add.** You point the chain at a finished video and say where it should go, for example YouTube and
   TikTok. The chain checks the file and creates one *target* for each platform. A target is simply "this
   video on that platform". Each target moves through the steps on its own, so a problem on TikTok never
   holds back YouTube.
2. **Draft.** The chain writes a title and caption for each target, within that platform's limits. By
   default the draft is the notes you gave when adding the video. If you turn on an AI writer, it writes a
   draft suited to each platform from your notes and a few still frames of the video.
3. **Approve.** You read exactly what will be published: the file, the account, the text, the visibility
   and the time. If it is right, you type back a short code that the screen shows you. The approval covers
   that exact version. If you edit anything afterwards, it has to be approved again.
4. **Publish.** The chain uploads the video. If your computer crashes or the connection drops halfway, the
   next run continues the same upload instead of starting a new one, so you never end up with the video
   posted twice. When the chain cannot tell whether a post went out, it stops and asks you to look, rather
   than guessing.
5. **Verify.** A little later the chain reads the post back from the platform and compares it with what you
   approved. If someone changed it in the meantime, the chain tells you. A post the platform will not show
   back, such as a private TikTok post, is marked *live, not checked* instead of verified.

It is a command-line tool. You can run it yourself, or let a coding agent such as Claude Code, Codex or
Gemini CLI run it for you through its MCP server. Through it, the agent can do everything except approve,
which needs you at the keyboard. An agent that may also run any command on your computer could type the
approval code itself, so read [what the approval stops](SECURITY.md) before you give it that.

## Try it in five minutes, with no accounts

You need Python 3.12 or newer, [uv](https://docs.astral.sh/uv/) (a tool that installs Python projects) and
ffmpeg ([how to install it](docs/setup/ffmpeg.md)).

```
git clone https://github.com/moisesvivass/video-chain
cd video-chain
uv sync
uv run videochain init --timezone America/Toronto
uv run videochain doctor
```

`init` creates your settings file and prints where it is. `doctor` checks that ffmpeg, your settings and
your computer's password store are all in order, and tells you how to fix whatever is not.

Run every `uv run videochain` command from inside the `video-chain` folder. From anywhere else, uv answers
"program not found".

If you have no video at hand, this makes an 8-second vertical test clip:

```
ffmpeg -f lavfi -i testsrc=size=1080x1920:rate=30:d=8 -f lavfi -i sine=frequency=440:duration=8 -c:v libx264 -pix_fmt yuv420p -c:a aac -shortest test.mp4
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

## Connect a real platform

Each platform needs a developer app of your own. This is the slow part, but you do it once per platform,
and the guides walk you through every screen.

| Platform | Guide | Can schedule a post itself | Good to know |
|---|---|---|---|
| YouTube | [docs/setup/youtube.md](docs/setup/youtube.md) | Yes | About 100 uploads a day per developer app |
| Instagram | [docs/setup/meta.md](docs/setup/meta.md) | No, the chain waits | Needs a professional account linked to a Facebook Page |
| Facebook Page | [docs/setup/meta.md](docs/setup/meta.md) | Yes, from 10 minutes to 29 days ahead | Reels of 3 to 90 seconds |
| TikTok | [docs/setup/tiktok.md](docs/setup/tiktok.md) | No, the chain waits | Posts stay private until TikTok reviews your app |
| Pinterest | [docs/setup/pinterest.md](docs/setup/pinterest.md) | No, the chain waits | No video Pins until Pinterest grants Standard access |

Each guide ends the same way. You turn the platform on in your settings file, run
`uv run videochain connect <platform>`, sign in through the browser window that opens, and check the result
with `uv run videochain doctor`. The secret keys you paste go into your operating system's password store
(Windows Credential Manager, macOS Keychain, or the Linux keyring), never into the settings file.

Why every person creates their own app, instead of sharing one, is explained in
[decision 0005](docs/decisions/0005-bring-your-own-apps.md). In short, a shared app would put everyone's
access in one place, and one person's mistake could get it banned for everyone.

### Letting an AI write the drafts

This is optional. Without it, your own notes become the first draft for every platform, and you edit from
there.

The chain has one AI writer built in today, which uses Claude, Anthropic's model. Run
`uv run videochain connect claude` to store your Anthropic API key, then set `writer = "claude"` in your
settings file. Each video costs one small request, and the chain limits both the size of each request and
the number of AI calls per day. The guide is [docs/setup/anthropic.md](docs/setup/anthropic.md).

The writer is a separate piece of the code, so other models can be added without touching the rest.
Writers for OpenAI and Gemini, and one for a model running on your own computer through Ollama (free, and
nothing leaves your machine), are on the [roadmap](docs/roadmap.md).

## Use it from your desktop chat app

The easiest way: install `video-chain.mcpb` in Claude Desktop with a double click, fill in your keys in its
settings form, and ask in the chat. You approve each post in a card the chat app shows you, with no
terminal. The steps are in [docs/setup/desktop-extension.md](docs/setup/desktop-extension.md).

## Publish from an agent (MCP)

The chain has an MCP server, `videochain-mcp`, so an agent can do the work for you: add the video, write
the drafts, show you exactly what would go out, change what you ask, and publish once you approve. MCP is
an open standard, so the same server works with Claude Code, Codex, Gemini CLI and other agents.

To add it to Claude Code (use the full path of your copy of this repository, and your settings folder if
it is not the default one):

```
claude mcp add videochain -e VIDEOCHAIN_HOME=PATH/TO/SETTINGS -- uv --directory PATH/TO/video-chain run videochain-mcp
```

Other agents take the same command in their MCP settings: `uv --directory PATH run videochain-mcp`, with
`VIDEOCHAIN_HOME` set, or `--home FOLDER` at the end.

The agent gets eleven tools: `setup`, `connect`, `status`, `show`, `add`, `draft`, `edit`, `approve`, `retry`,
`cancel` and `publish`. The decisions stay with you:

- **Approving.** The `approve` tool shows you exactly what will go out in an approval card, and only you can
  answer it. In an agent or app that cannot show the card, you run `videochain approve TARGET` in your own
  terminal instead. Either way, nothing you have not approved is published.
- **Settling an uncertain post** (`resolve`) and **accepting a changed one** (`accept`) are not tools: you
  look at the network yourself first.

The agent never sees your keys: you connect each network with `videochain connect`, as before. The server
reads your settings when it starts, so restart the agent after changing them.

## Settings for each network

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

## Scheduling a post

Add `--at` with a date and time in your own timezone:

```
uv run videochain add video.mp4 --to youtube --at "2026-12-20 18:00" --visibility public
```

YouTube and Facebook accept the time themselves. The chain uploads the video now, and the platform
publishes it at that moment, even if your computer is off by then. A scheduled YouTube video goes public
at its time, so it needs `--visibility public`.

Instagram, TikTok and Pinterest cannot schedule through their APIs. For them the target waits on your
computer, and `uv run videochain tick` publishes it once the time has come. To make that automatic, have
your system run `tick` every few minutes (Task Scheduler on Windows, cron or launchd on macOS and Linux).
For those platforms the computer has to be on at the scheduled time.

## Videos you already published

`uv run videochain catalog` lists your recent posts on each connected platform, groups the ones that are
the same video (it compares their length), and shows where each video is still missing.

To re-publish an old video, the best source is your *master*: the full-quality file you exported from your
editor. Set `masters_dir` in your settings to the folder that holds them, and the catalog names the master
for each video. Then add it like any other video, to the platforms where it is missing.

If you no longer have the master, `uv run videochain fetch instagram POST_ID` downloads the copy Instagram
holds. That copy is usually lower quality, and Instagram returns no file at all for videos with licensed
music, so treat it as a last resort.

## What the chain promises

**Nothing is published without your approval of that exact version.** The approval is tied to a fingerprint
of the file, the text, the account, the visibility and the time. Change any of them and the chain asks you
to approve again. An approval also runs out: after a week, or a day after the post's scheduled time if that
is later, the chain sends the post back for you to look at again, so a forgotten yes never publishes.

**A video is never uploaded twice by accident.** Before an upload starts, the chain records that it is
about to try. If something fails at a moment where it cannot tell whether the post went out, the target
becomes *uncertain* and waits for you. You check the platform and tell the chain what you found with
`uv run videochain resolve`. It never retries on a guess.

**Your keys stay in your computer's password store.** They never go in the settings file, on the command
line where your shell would remember them, or in an error message or a log. The chain refuses to start if
it finds something that looks like a key in its settings file.

**Every step is written down.** `uv run videochain show 1` lists the full history of target 1, and that
history cannot be edited.

To go further, [docs/architecture.md](docs/architecture.md) explains how the code is built and why, and
[docs/decisions/](docs/decisions/) records the choices that shaped it. [SECURITY.md](SECURITY.md) describes
what the chain protects and how, and [TESTING.md](TESTING.md) is a step-by-step plan to test it yourself.

## All the commands

| Command | What it does |
|---|---|
| `init` | Creates a settings file to start from |
| `doctor` | Checks ffmpeg, your settings, the password store and each platform, and says how to fix what is missing |
| `connect NAME` | Connects a platform account, or stores your Anthropic key |
| `add VIDEO --to a,b` | Adds a finished video and the platforms it goes to. Options: `--at`, `--visibility`, `--mute`, `--notes`, `--option` |
| `draft POST` | Writes the first drafts for a video |
| `edit TARGET` | Changes the title, text, tags, visibility or time, and cancels any approval |
| `cancel TARGET` | Stops a target that has not gone out yet, for good |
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

`uv run videochain COMMAND --help` explains the options of any command.

## Working on the code

```
uv sync
uv run pytest
uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy
```

The tests take under a minute, and the ones that need ffmpeg are skipped if it is not installed. Every
change to `main` goes through a pull request. Continuous integration runs the tests on Windows, macOS and
Linux, scans the history for leaked keys, and checks the dependencies for known vulnerabilities.

If you are a coding agent, read [AGENTS.md](AGENTS.md) first.

## Author

**Moises Vivas** — Data and analytics tools · Python · SQL · React · AI-assisted development · Toronto, Canada

- GitHub: [github.com/moisesvivass](https://github.com/moisesvivass)
- LinkedIn: [linkedin.com/in/moisesvivas](https://linkedin.com/in/moisesvivas)

MIT licensed. See [LICENSE](LICENSE).
