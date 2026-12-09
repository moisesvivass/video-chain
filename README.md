# video-chain

You finished a video. You want it on YouTube, Instagram, TikTok, Facebook and Pinterest, or on two of
them, without opening each app and filling the same form five times.

video-chain does that from your own computer, through each platform's official API, with your own
developer keys. It writes a first draft of the caption for each platform (your notes, or Claude if you
want), shows you exactly what will go out, and publishes only what you approve. Where a platform's API can
schedule, it schedules there; where it cannot, it waits and publishes at the time you chose.

```
add ──> draft ──> approve ──> publish ──> verify
         │          │           │           └─ reads the post back and compares it with what you approved
         │          │           └─ uploads once, resumes after a crash, never uploads twice
         │          └─ you, at a terminal, typing a short code
         └─ one draft per platform, within each platform's limits
```

It is a command-line tool, made to be used by a person with the help of a coding agent (Claude Code,
Codex, Gemini CLI) that can read this repository and walk you through it. The agent can do everything
except approve: that step is yours.

## Try it in five minutes, with no accounts

You need Python 3.12+, [uv](https://docs.astral.sh/uv/) and ffmpeg ([how to install](docs/setup/ffmpeg.md)).

```
git clone https://github.com/moisesvivass/video-chain
cd video-chain
uv sync
uv run videochain init --timezone America/Toronto
uv run videochain doctor
uv run videochain add path/to/video.mp4 --to local --notes "What the video is about"
uv run videochain draft 1
uv run videochain show 1
uv run videochain approve 1
uv run videochain publish 1
uv run videochain status
```

Run every `uv run videochain` command from inside the `video-chain` folder: elsewhere uv answers
"program not found".

No video at hand? This makes an 8-second vertical test clip:

```
ffmpeg -f lavfi -i testsrc=size=1080x1920:rate=30:d=8 -f lavfi -i sine=frequency=440:duration=8 -c:v libx264 -pix_fmt yuv420p -c:a aac -shortest test.mp4
```

`init` writes your settings to your user's config folder (it prints the path; `doctor` shows it too). To
keep everything in another folder, set `VIDEOCHAIN_HOME` before running any command. It must not be a
folder git would track.

The `local` platform "publishes" into a folder (`export_dir` in your settings, by default `exports` inside
the settings folder) with a JSON file beside each video. Give each install its own: two installs that share
one would number their posts from 1 in the same place. Nothing leaves your computer. It is the same flow the real platforms use.

## Connect real platforms

Each platform needs a developer app of your own. That is the slow part, and it is done once.
Follow the guide for each platform you use:

| Platform | Guide | Schedules in its own API | Good to know |
|---|---|---|---|
| YouTube | [docs/setup/youtube.md](docs/setup/youtube.md) | Yes | Upload quota: about 100 videos a day |
| Instagram | [docs/setup/meta.md](docs/setup/meta.md) | No (the chain waits) | Needs a professional account linked to a Facebook Page |
| Facebook Page | [docs/setup/meta.md](docs/setup/meta.md) | Yes, 10 min to 29 days ahead | Reels of 3 to 90 seconds |
| TikTok | [docs/setup/tiktok.md](docs/setup/tiktok.md) | No (the chain waits) | Private only until TikTok audits your app |
| Pinterest | [docs/setup/pinterest.md](docs/setup/pinterest.md) | No (the chain waits) | Trial apps: Pins visible only to you |

Then, for each one: enable it in your settings file, run `videochain connect <platform>`, and check with
`videochain doctor`. The facts behind each adapter are in [docs/platforms/](docs/platforms/).

To let Claude write the first drafts: `videochain connect claude` (stores your Anthropic key in the OS
keyring) and set `writer = "claude"`. One request per video, with a few small frames, capped in size
and in number per day. See [docs/setup/anthropic.md](docs/setup/anthropic.md).

## Scheduling

`videochain add VIDEO --to youtube,tiktok --at "2026-12-20 18:00"` sets the time in your timezone. YouTube
and Facebook receive the time and hold the post themselves. For the others the target waits as `queued`,
and `videochain tick` publishes it when it is due. Run `tick` from your OS scheduler every few minutes
(Task Scheduler on Windows, cron or launchd elsewhere); the computer has to be on at that time.

## Old videos

`videochain catalog` lists your recent posts on each connected platform, groups them into videos by
length, and shows where each one is missing. Your best source for re-publishing is a folder of masters
(the 1080p files you exported): point `masters_dir` at it and the catalog names the matching file. Then
`videochain add MASTER --to <the missing platforms>`.

Without a master, `videochain fetch instagram POST_ID` downloads the platform's copy. It is lower quality
(often 720p), and videos with licensed music come back with no file at all, so it is a fallback, not the
source.

## Where it is going

Today the chain is a command-line engine. The goal is a friendly program on top of it: see
[docs/roadmap.md](docs/roadmap.md), written from what real runs showed.

## What it promises

- **Nothing goes out without your approval of that exact version.** The approval is bound to a digest of
  the file, the text, the visibility and the time. Change anything and it must be approved again.
- **An upload is never started twice.** If something fails at a point where the chain cannot tell whether
  the post went out, it stops and asks you (`videochain resolve`) instead of trying again.
- **Your keys stay in your OS keyring.** Never in the settings file, never on the command line, never in
  an error message.
- **Every step is recorded.** `videochain show TARGET` lists the history; the log cannot be edited.

How it is built, and why: [docs/architecture.md](docs/architecture.md). Decisions:
[docs/decisions/](docs/decisions/). Security: [SECURITY.md](SECURITY.md). Testing it yourself:
[TESTING.md](TESTING.md).

## Commands

| Command | What it does |
|---|---|
| `init` | Write a settings file to start from |
| `doctor [--json]` | Check ffmpeg, settings, the keyring and each platform |
| `connect NAME` | Connect a platform account, or store your Anthropic key |
| `add VIDEO --to a,b` | Add a finished video and the platforms it goes to (`--at`, `--visibility`, `--mute`, `--notes`) |
| `draft POST` | Write the first drafts for a post |
| `edit TARGET` | Change the title, text, tags, visibility or time (voids the approval) |
| `show TARGET` | The draft, settings and history of one target |
| `approve TARGET` | Review exactly what will be published, and approve it |
| `publish TARGET` | Publish an approved target now (or queue it for its time), or take the next step for one in progress (continue an upload, check an uncertain post, verify a published one) |
| `tick` | Do everything that is due: queued posts, resumes, checks |
| `resolve TARGET` | Settle an uncertain target after checking the platform yourself |
| `accept TARGET` | Accept a post that differs from what was approved |
| `status` | Every post and where each platform stands |
| `catalog` | Your recent posts on each platform, matched to your masters, and where each is missing |
| `fetch PLATFORM POST_ID` | Download one of your posts when you have no master (lower quality) |

## Working on the code

```
uv sync
uv run pytest            # about 30 s; the ffmpeg tests skip if ffmpeg is missing
uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy
```

Coding agents: read [AGENTS.md](AGENTS.md) first.

## Author

**Moises Vivas** — Data and analytics tools · Python · SQL · React · AI-assisted development · Toronto, Canada

- GitHub: [github.com/moisesvivass](https://github.com/moisesvivass)
- LinkedIn: [linkedin.com/in/moisesvivas](https://linkedin.com/in/moisesvivas)

MIT licensed. See [LICENSE](LICENSE).
