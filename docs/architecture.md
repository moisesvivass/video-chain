# Architecture

video-chain takes one finished video and publishes it to the platforms a person chooses, through each
platform's official API, with the person's own developer keys. Nothing is published without the person's
approval of the exact file, text, account and visibility, and the chain never starts a second upload for
the same target.

## The flow

A video goes through five steps:

1. **Add.** The chain reads the file and creates one target for each platform the person chose.
2. **Draft.** Each target gets a draft, written by an AI writer or taken from the person's notes. Every edit
   is stored as a new version, never written over the old one.
3. **Approve.** A person approves each target: on the approval page in their browser (one page for all the networks
   of a video), at an interactive terminal, or on a card in the chat if they turned cards on. Nothing else can approve (rule 4).
4. **Publish.** The gate checks that the approval is still current and that no upload is already open,
   then hands the target to the platform's adapter.
5. **Verify.** The chain reads the post back from the platform and compares it with what was approved.

A **post** is one video. A **target** is that post on one platform and one account. Every step works on
targets, so one platform failing never holds the others.

## Layers

Each layer imports only from the layers above it in this list. A test checks this.

| Package | Holds | Does I/O |
|---|---|---|
| `videochain.domain` | Types, the target state machine, the approval digest, error kinds, the gate decision, credential shapes and paste checks, and the protocols other layers implement (`Platform`, `TokenProvider`, `Clock`) | No |
| `videochain.store` | SQLite: one repository per aggregate (posts, targets with drafts, approvals and intents, events) | Disk |
| `videochain.media` | Reading a video and preparing it for a platform (PyAV, which carries the ffmpeg libraries), the masters folder | Disk |
| `videochain.auth` | Secret storage (OS keyring) and the OAuth loopback flow; implements `TokenProvider` | Keyring, network |
| `videochain.platforms` | One adapter per platform implementing `Platform`; shared HTTP helpers in `_http.py`. Adapters get tokens, the clock and the HTTP client injected; they never import `auth` or `store` | Network |
| `videochain.recipe` | Draft writers: Claude (one call per video) or manual | Network |
| `videochain.services` | One module per use case: add, draft, edit, approve, publish, verify, tick, catalog, connect, agenda (what needs doing, for an agent working on its own), plus the shared `context`. `resolve` is a function in `services.publish`, and `doctor` lives in `frontend`. `services.publish` is the only code allowed to call `Platform.publish` (a test checks this) | Via the layers above |
| `videochain.config` | The settings file: parsing, validation, the template. Refuses a settings file that holds a secret, and a settings folder git would track | Disk |
| `videochain.frontend` | What both front ends share: wiring the chain from the settings, what each command does and the words it answers with, the refusals a person can act on, the review screen (`screen`: one description of a post that the page, the card and the terminal all show), the `doctor` checks, setting up from a chat (`onboard`), and the setup page in the browser where a person pastes their keys and connects each network (`setup_page`) | Via the layers above |
| `videochain.cli` | Argument parsing and printing only; each command calls one function of `frontend` | Terminal |
| `videochain.mcp` | The MCP server (`videochain-mcp`): tools for an agent over the same `frontend` calls. It never imports `cli`. `approve`, `resolve` and `accept` are tools that put a page in front of the person and take only the person's answer | stdio, or HTTP on `127.0.0.1` with `--http` |

## Target states

A target moves through these states. The normal path is the top line; the others are what happens when
something goes wrong or a person changes their mind.

```
new ─> drafted ─> approved ─> publishing ─> processing ─> published ─> verified
          ^  │         │  │         │  │           │             │
          │  │         │  └> queued ┘  ├> paused ──┘ (resumes)   └> mismatch ─> verified (person)
          │  │         │               ├> uncertain ─> published (found, or person gives the id)
          │  │         │               │           └> drafted (person declares nothing was posted)
          │  │         │               └> failed ─> drafted
          └──┴─────────┘ any edit after approval returns the target to drafted
new, drafted, approved, queued, paused ─> cancelled ─> new (the video is added again)
paused ─> drafted (its approval ran out with nothing sent) or uncertain (with something sent)
```

- `queued`: approved, waiting for its time on a platform that cannot schedule through its API.
- `publishing`: an intent is open and the adapter is working. If the chain finds a `publishing` target at
  startup (a crash), it resumes from the saved checkpoint when there is one, and otherwise marks it
  `uncertain`.
- `processing`: the platform accepted the upload and is still processing it. After 24 hours it becomes
  `uncertain`, so a person can answer.
- `paused`: a limit or an auth error. It keeps the intent and resumes from the checkpoint, unless the approval
  ran out meanwhile. A person can cancel it: at once if nothing was sent, and through `uncertain` if
  something was.
- `cancelled`: it never goes out, unless the video is added again. Then it starts over and needs a new approval.
- `uncertain`: something may have been posted. See rule 2.

The transition table lives in `domain/states.py`. Every state change goes through it, and property tests
check that no sequence of events breaks the rules below.

## The Platform protocol

```python
class Platform(Protocol):
    name: str
    capabilities: Capabilities  # max visibility, native scheduling, limits, readable fields

    def validate(self, request: PublishRequest) -> list[Problem]: ...  # no network
    def publish(
        self, request: PublishRequest, checkpoint: Checkpoint | None, save: Callable[[Checkpoint], None]
    ) -> Published | Processing: ...
    def reconcile(self, request: PublishRequest, checkpoint: Checkpoint | None) -> Found | NotFound | CannotTell: ...
    def readback(self, remote_id: str) -> RemotePost: ...
```

- `publish` is one resumable call. The adapter calls `save` after every durable step (a session URI, a
  container id, an upload offset), and the service stores the checkpoint on the intent row in the same
  transaction. Calling `publish` again with a checkpoint resumes, or polls a `Processing` result.
- Errors are raised as `PlatformError(kind, reason, retry_after, advice=...)`. `reason` is the platform's own
  words, kept for agents and the history. `advice` is optional: one plain sentence for the person, with the one
  thing to do next and no codes or web addresses. It is stored beside the error (`last_advice`). The approval
  page shows the advice, or a plain line for the error kind, and folds the reason away under Details.
- Optional protocols: `SupportsCatalog` (list one's own posts), `SupportsDownload` (download one's own
  video file) and `SupportsAccountCheck` (what about the connected account stops a post, asked before
  approval). Only the platforms that allow it implement them.

## The rules the code enforces

These live in code and are tested. They are not instructions to a model.

1. **The chain never starts a second upload for a target.** The gate writes an intent row before the
   adapter is called. A partial unique index (`target_id WHERE released_at IS NULL`) makes a second open
   intent impossible. An intent is released only when an error proves nothing was posted, when a paused target
   that had sent nothing is cancelled or its approval runs out, or when a person
   says the post is not there (`resolve`). This cannot survive the database being deleted, and the docs
   say so.
2. **Uncertain is its own state.** An error that does not prove nothing was posted makes the target
   `uncertain`. The chain asks the platform (`reconcile`). Found means published. Not found or cannot tell
   is never permission to retry: a person decides with `resolve`.
3. **The approval is bound to a digest.** The digest (versioned, over a canonical JSON) covers the
   prepared file's hash, the draft version and text, the account id, the visibility, the schedule and the
   sound decision. The gate recomputes it before publishing and refuses if it changed. Publish and resume
   also re-hash the file on disk: a file changed or missing is refused before an upload, and is uncertain
   during one.
4. **Approving needs a person.** There are three ways to approve, and each takes its answer from a person,
   never from the model or from a tool argument (decision 0006):
   - The command `videochain approve` refuses without an interactive terminal and asks for a short code
     typed back.
   - The MCP `approve` tool opens an approval page in the person's browser, served on `127.0.0.1`, with
     Post now and Not now buttons. The yes starts the upload, so nobody asks twice. One page can ask about
     every network of one video; each post keeps its own digest and can be left out.
   - With `--approval-cards`, the tool asks the chat app to show a card instead (MCP form elicitation). The
     app answers it, so it is opt-in, and never offered to an agent that connects over HTTP.

   Every way shows the same review screen and approves the digest of exactly what was shown (rule 3).
   There is no flag or environment variable that bypasses it. Coding agents are told never to approve
   (AGENTS.md); the code makes it hard, not impossible, and SECURITY.md says so.
5. **Five error kinds, each with one handling.**
   - `transient`: retry with backoff, only on calls marked idempotent.
   - `limit`: pause until the reset time.
   - `auth`: pause and ask the person to reconnect.
   - `invalid`: fail with the reason.
   - `uncertain`: rule 2.

   An error an adapter does not map is `uncertain` once any request body was sent, and `invalid` before.
   A platform that rejects a post after accepting it (moderation, copyright) ends in `failed`, with the
   platform's reason. Each adapter's error table has its own test.
6. **Secrets never leave the keyring.** A test plants a sentinel secret, runs the whole flow against
   mocked platforms, and checks that it appears in no log, no output and no database row. Secrets are never
   accepted as command-line arguments. The chain refuses a settings file that holds a secret (it names the
   line, never the value), and a settings folder that git would track (inside a repository, unless the
   folder has its own `.gitignore` of `*`). A pasted client secret is checked, and kept only once the
   platform accepts it.
7. **The state row is the source of truth.** Every state change and its event are written in one
   transaction. The events table is append-only, enforced by SQLite triggers.
8. **One runner at a time.** `publish` and `tick` take a lock, so a scheduled `tick` and a manual run
   never act on the same target together. The MCP server looks every minute for approved posts whose time came
   (`send_due`) and sends them through the same path.
9. **Time is injected.** The clock is a parameter everywhere; schedules are stored in UTC and shown in the
   person's timezone.
10. **Verify allows for delay.** Platforms show changes with a delay, so verify retries for a window
    before it calls a target `mismatch`. When the platform itself says a live post lost part of what was
    approved (`Published.dropped`), the target is `mismatch` at once.

## Platforms

Each adapter declares what its platform can do, so the review screen and `doctor` can say it plainly:

- `visibilities`: which visibilities a post can have with this app (for example, only private for an
  unaudited TikTok app).
- `native_schedule`: the API can schedule a post. When it cannot, the target waits as `queued` and
  it goes out when it is due, sent by the running MCP server or by `videochain tick` (the computer must be on).
- `account_name()`: the account as a person knows it, asked of the network, so the review names the real one.
- `declares(request)`: what the post declares on this platform, in plain words.
- `readback_fields`: which fields verify can compare.
- `limits`: duration, size and text lengths.

The verified API facts for each platform are in `docs/platforms/`. The `local` adapter needs no keys. It
writes the prepared file and a JSON sidecar to an export folder, so the whole flow can be tried before any
developer app exists. A fault-injecting fake adapter lives in the tests.

## Sources of video

The **masters folder** is the main source: the person's own finished files. The Instagram API is a shortcut
for people who publish there first: it can download their own Reels, except those with licensed audio,
which Meta does not serve. YouTube and TikTok do not serve video files through their APIs; for them the API
is a reference (titles, dates) and the file comes from the masters folder.

## What the AI does

The built-in Claude writer is optional. One Claude call per video writes a draft for each target from the
person's notes, the video's length and shape, and four still frames. Nothing else is sent: no file name and
no transcript. The output is validated against a schema; anything that fails validation is an error, never
guessed at. The AI returns data only. It has no access to the publisher.

An agent that drives the chain over MCP can write the drafts itself with the `edit` tool. Its text goes
through the same limits and the same review screen, and a person still approves it.
