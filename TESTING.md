# Testing video-chain yourself

A step-by-step plan to try the chain on your own machine, from no accounts at all to each real platform.
Go in order and stop at the first step that does not behave as described.

## 1. The automated tests

```
uv sync
uv run pytest
```
Everything should pass (a test about POSIX file modes is skipped on Windows). The suite covers the state
machine, the approval gate, crash recovery at every upload step, each platform's error table against
mocked APIs, and the full command line on the `local` platform.

## 2. The whole flow, locally

Use a separate settings folder so your real settings stay clean:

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
| Draft | `uv run videochain draft 1` | `Target 1: draft v1 by person` |
| Look | `uv run videochain show 1` | The draft and its history |
| Approve from a script | `echo yes \| uv run videochain approve 1` | Refused: needs an interactive terminal |
| Approve with a wrong code | `uv run videochain approve 1`, type `yes` | `Not approved.` |
| Approve | `uv run videochain approve 1`, type the code shown | `Approved.` |
| Edit after approval | `uv run videochain edit 1 --title "New"` | Back to `drafted` |
| Publish without approval | `uv run videochain publish 1` | Refused: not approved |
| Approve again, publish | `approve 1`, then `publish 1` | `published`, a `file:` URL |
| Verify | `uv run videochain tick` | `published` → `verified` |
| Status | `uv run videochain status` | One row, `verified` |

Open the export folder: the video and `post.json` are there.

**Scheduling.** `add another.mp4 --to local --at "<two minutes from now>"`, draft, approve, publish: it
says `queued`. Run `tick` before the time (still queued) and after (published).

**Two runs at once.** Start `tick` in two terminals at the same moment: one says another run is in
progress.

## 3. Claude drafts (optional)

Follow `docs/setup/anthropic.md`, then `uv run videochain draft POST` on a new post. Check the drafts with
`show`. Set a tiny `DAILY_CAP` locally if you want to see the cap message.

## 4. One real platform at a time

Start with the platform whose developer app you already have. Follow its guide in `docs/setup/`, then:

1. `uv run videochain connect <platform>`: a browser opens; after you allow it, the terminal says connected.
2. `uv run videochain doctor`: the platform line says `ok`.
3. Add a short test video **with private visibility** (`--visibility private`), draft, approve, publish.
4. Check the post on the platform itself, then run `tick` and confirm it ends `verified`.
5. Edit the post's title on the platform, wait for the verify window (30 minutes), run `tick`: `mismatch`.
   `accept TARGET` settles it.

Each platform sheet in `docs/platforms/` lists facts marked **UNVERIFIED**. A first real run is the moment
to confirm them; write down what you saw and update the sheet.

## 5. Failure on purpose

- Turn off Wi-Fi during a publish: the target pauses (or, if the upload may have gone through, becomes
  `uncertain` and asks you to check). Turn it back on and run `tick`.
- Revoke the app's access on the platform, then publish: the target pauses with "run `videochain connect`".
  Reconnect and run `tick`.
- Kill the terminal in the middle of an upload, then run `tick`: it resumes from the saved session, or asks
  you if it cannot tell. It never starts a second upload.
