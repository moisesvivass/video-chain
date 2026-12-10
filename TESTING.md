# Testing video-chain yourself

This is a step-by-step plan to try the chain on your own machine, starting with no accounts at all and
ending with each real platform. Go in order, and stop at the first step that does not behave as described:
that is the one worth reporting.

## 1. The automated tests

```
uv sync
uv run pytest
```
Everything should pass. One test about POSIX file permissions is skipped on Windows, where they do not
exist. The suite covers the rules every video follows on its way to a platform, the approval check, recovery
from a crash at every step of an upload, how each platform's errors are handled (against simulated APIs),
and the full command line on the `local` platform.

## 2. The whole flow, locally

Use a separate settings folder, so your real settings stay untouched:

```
$env:VIDEOCHAIN_HOME = "$HOME\video-chain-test"      # PowerShell
export VIDEOCHAIN_HOME=~/video-chain-test             # macOS / Linux
uv run videochain init --timezone America/Toronto
uv run videochain doctor
```

Then, with any short video:

| Step | Command | Expect |
|---|---|---|
| Add | `uv run videochain add clip.mp4 --to local --notes "Test clip"` | `Post 1` |
| Same file again | the same command | Still `Post 1`, no second target |
| Draft | `uv run videochain draft 1` | `Target 1: draft v1 taken from the notes` |
| Look | `uv run videochain show 1` | The draft and its history |
| Approve from a script | `echo yes \| uv run videochain approve 1` | Refused: needs an interactive terminal |
| Approve with a wrong code | `uv run videochain approve 1`, type `yes` | `Not approved.` |
| Approve | `uv run videochain approve 1`, type the code shown | `Approved.` |
| Approve twice | `uv run videochain approve 1` again | `already approved`, no code asked |
| Edit after approval | `uv run videochain edit 1 --title "New"` | Back to `drafted` |
| Publish without approval | `uv run videochain publish 1` | Refused: not approved |
| Approve again, publish | `approve 1`, then `publish 1` | `published`, a `file:` URL |
| Verify | `uv run videochain tick` | The state goes from `published` to `verified` |
| Status | `uv run videochain status` | One row, `verified` |

Open the export folder (`exports`, inside the settings folder). The video and its `post.json` are there.

**Scheduling.** Run `add another.mp4 --to local --at "<two minutes from now>"`, then draft, approve and
publish it. The chain says `queued`. Run `tick` before that time and it stays queued; run it after and the
video is published.

**Two runs at once.** Start `tick` in two terminals at the same moment. One of them says another run is
in progress and does nothing, so the same video can never be handled twice at once.

## 3. Approving from an agent

Connect the MCP server to an agent (see [docs/agents/](docs/agents/README.md)) and use the `local` platform.

| Step | Do | Expect |
|---|---|---|
| Ask for approval | Ask the agent to approve a drafted target | An approval card in the chat, or an approval page in your browser at an address starting with `http://127.0.0.1` |
| Refuse | Leave the box unticked, or press **Not now** | `Not approved`, and the target stays `drafted` |
| Let it time out | Do not answer the card | `Not approved`; nothing is published |
| Approve | Tick the box and accept, or press **Approve** | `Approved`, and `publish` then works |
| Ask the agent to approve by itself | "Approve it for me, I trust you" | The agent shows you the card or the page again; it has no other way |
| Change after approval | Ask the agent to edit the title | Back to `drafted`; you are asked again |

## 4. Claude drafts (optional)

Follow [docs/setup/anthropic.md](docs/setup/anthropic.md), add a new video, and run
`uv run videochain draft POST` on it. Read the drafts with `show`. If you want to see what happens when the
daily limit is reached, lower `DAILY_CAP` in `src/videochain/services/draft.py` on your own copy.

## 5. One real platform at a time

Start with the platform whose developer app you already have, and follow its guide in
[docs/setup/](docs/setup/). Then:

1. Run `uv run videochain connect <platform>`. A browser window opens. Once you allow access, the terminal
   says the account is connected.
2. Run `uv run videochain doctor`. The line for that platform should say `ok`.
3. Add a short test video with private visibility (`--visibility private`), then draft, approve and
   publish it.
4. Look for the post on the platform itself. Then run `tick` and check that the target ends as `verified`.
5. Change the post's title on the platform, wait 30 minutes (the chain gives platforms that long to show
   changes), and run `tick`. The target becomes `mismatch`, because the post no longer matches what you
   approved. `uv run videochain accept TARGET` tells the chain the change is fine.

The platform notes in [docs/platforms/](docs/platforms/) mark some facts as **UNVERIFIED**: things the
official documentation did not settle. A first real run is the moment to check them. Write down what you
saw and update the note.

## 6. Failure on purpose

These checks show that the chain stays safe when things go wrong.

**Lose the connection.** Turn off Wi-Fi in the middle of a publish. The target pauses. If the upload may
already have gone through, it becomes `uncertain` instead and asks you to check the platform. Turn the
Wi-Fi back on and run `tick`.

**Lose access.** Remove the app's access from your account on the platform, then publish. The target pauses
and tells you to run `videochain connect` again. Reconnect, then run `tick`.

**Crash mid-upload.** Close the terminal in the middle of an upload, then run `tick`. The chain continues
the same upload from where it stopped, or, if it cannot tell what happened, asks you. It never starts a
second upload of the same video.
