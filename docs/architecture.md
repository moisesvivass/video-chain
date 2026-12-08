# Architecture

video-chain takes one finished video and publishes it to the platforms a person chooses, through each
platform's official API, with the person's own developer keys. Nothing is published without the person's
approval of the exact text, file, account and visibility, and nothing is ever uploaded twice.

## The flow

```
add ──> draft ──> review/approve ──> publish ──> verify
 │        │             │               │           │
 │        │             │               │           └─ read the post back, compare to what was approved
 │        │             │               └─ the gate: approval current? first attempt? then the adapter
 │        │             └─ a person, at an interactive terminal, approves each target
 │        └─ one draft per platform: written by Claude, or by hand
 └─ probe the file (hash, duration, size), create one target per chosen platform
```

A **post** is one video. A **target** is that post on one platform. Every step works on targets, so one
platform failing never holds the others.

## Layers

Each layer imports only from the layers above it in this list.

| Package | Holds | Does I/O |
|---|---|---|
| `videochain.domain` | Types, the approval digest, error kinds, the pure policy (`next_step`) | No |
| `videochain.store` | SQLite: posts, targets, approvals, upload intents, append-only events | Disk |
| `videochain.platforms` | One adapter per platform behind one `Platform` protocol, each declaring its capabilities | Network |
| `videochain.media` | ffprobe/ffmpeg, the masters folder | Disk, processes |
| `videochain.recipe` | Draft writers: Claude (one call per video) or manual | Network |
| `videochain.auth` | Secret storage (OS keyring) and the OAuth loopback flow | Keyring, network |
| `videochain.services` | The use cases: add, draft, approve, publish (through the gate), verify, tick, catalog, doctor | Via the layers above |
| `videochain.cli` | Argument parsing and printing only; every command calls one service | Terminal |

## The rules the code enforces

These live in code and are tested. They are not instructions to a model.

1. **One upload per target.** Before an adapter is called, the gate writes an intent row. A database unique
   constraint on the target makes a second intent impossible. The intent stores the adapter's checkpoint
   (for example a resumable session URI) as soon as the adapter reports one.
2. **Uncertain is its own state.** If a publish call fails in a way that does not prove nothing was posted
   (timeout, connection drop, a 5xx after the upload began), the target becomes `uncertain`. The chain then
   asks the platform (`reconcile`). Found means published. Not found is never permission to retry: a person
   decides with `videochain resolve`.
3. **The approval is bound to a digest.** The digest covers the file hash, the text, the account, the
   visibility, the schedule and the sound decision. The gate recomputes it before publishing and refuses if
   it changed.
4. **Approving needs a person.** `approve` requires an interactive terminal and a short code typed back.
   Coding agents are told never to approve (AGENTS.md); the code makes it hard, not impossible, and the
   private-by-default visibility is the backstop. SECURITY.md says this plainly.
5. **Five error kinds, each with one handling.** `transient` (retry with backoff, only on idempotent calls),
   `limit` (pause until the reset time), `auth` (pause, reconnect), `invalid` (fail with the reason),
   `uncertain` (rule 2). Each adapter maps its platform's errors with a table that has its own test.
6. **Secrets never leave the keyring.** No secret is printed, logged, written to the database or accepted as
   a command-line argument. `doctor` shows names and states, never values.
7. **The state row is the source of truth.** Every state change and its event are written in one
   transaction. The events table is append-only, for auditing.

## Platforms

Each adapter declares what its platform can do, so the review screen and `doctor` can say it plainly:

- `max_visibility`: the most public a post can be with this app (for example `private` for an unaudited
  TikTok app).
- `native_schedule`: the API can schedule a post. When it cannot, the chain keeps the target `queued` and
  `videochain tick` publishes it when it is due (the computer must be on).
- `readback_fields`: which fields verify can compare.
- `limits`: duration, size, text lengths.

The `local` adapter needs no keys. It writes the prepared file and a JSON sidecar to an export folder, so
the whole flow can be tried before any developer app exists.

## Sources of video

The **masters folder** is the main source: the person's own finished files. The Instagram API is a shortcut
for people who publish there first: it can download their own Reels, except those with licensed audio,
which Meta does not serve. YouTube and TikTok APIs do not serve video files; for them the API is a
reference (titles, dates) and the file comes from the masters folder.

## What the AI does

One Claude call per video writes a draft per platform from a few frames, the file name, an optional
transcript and the person's notes. The output is validated against a schema; anything that fails
validation is an error, never guessed at. The AI returns data only. It has no access to the publisher.
