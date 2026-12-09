# Roadmap

## The goal: a friendly program

The chain under `src/` is the engine: the gate, intents, checkpoints and adapters. It must stay that way. The
goal is a program that a creator can use without a terminal, a settings file or knowing what OAuth is. The
command line stays as the engine's own interface, for scripts and for people who prefer it.

Every item below comes from a real run on test accounts (Dec 9 2026: the first private YouTube upload). Each
one is what a person actually struggled with, not a guess.

## Friction seen in the first real run

| What happened | What a friendly program does instead |
|---|---|
| Each new PowerShell window needed `cd` and `$env:VIDEOCHAIN_HOME` again, and commands run from a button started in the wrong folder (`program not found`). | One app to open. No folders or variables to set. |
| The client ID had to be typed into `config.toml` by hand. The first editor that opened showed an empty file. | A setup screen with one field per value, checked as it is entered. |
| The client secret went into a hidden terminal prompt. A bad paste gave a bare `HTTP 401`. | A paste field that checks the format (`GOCSPX-…`) before saving. Fixed in the engine: the error now says to use `--new-secret` (checked live against Google's token endpoint: a fake secret gives `invalid_client`, and the real secret with a made-up code gives `invalid_grant`, "connect again"). |
| `approve` waited for a typed code, and the next command ran before it was confirmed. | One screen: the exact post, and an Approve button. |
| After the upload, `publish` refused a target that was processing ("processing, not approved"). The way forward was `tick`, which nothing pointed to. | Progress shown live until the post is confirmed. Fixed in the engine: `publish` now continues a target in progress and verifies it (checked live: a second private upload went from processing to verified with a second `publish`). |
| The private video did not show on the channel page, which looked like a failure. | Show where the post is (Studio link) and that it is private. |
| Setting up the Google project took many console screens, including public home, privacy and terms pages. | A guided checklist per platform, with links that open the right screen and the values to paste. |

## Next steps

**The core comes first** (owner's decision, Dec 9 2026): connecting more platforms is worth nothing until
the core does what we want. The core is proven end to end on YouTube alone, with the `moitesting` test
channel: a folder of masters goes in once, gets drafts, is spread over the calendar, approved, published and
verified, and an agent can run all of it. Items 5, 6, 7 and 9 below are the core. Instagram, TikTok and
Pinterest (items 1 and 2) wait until the core is done.

1. **Instagram without a Facebook Page.** Paused. Instagram Login needs the video at a public URL (see
   decision 0003). Options and costs to be brought to the owner before any code.
2. **TikTok and Pinterest real tests** on the `moitesting` test accounts, the same way as YouTube.
3. **A local app over the engine.** A small web page served on the person's own computer, calling the same
   services the CLI calls, so nothing in the engine is duplicated. Screens: connect accounts, add a video,
   review and approve, see progress and history.
4. **Security gaps found in the Dec 9 2026 review**, each a small branch with tests:
   - `videochain disconnect <platform>`: revoke the token at the platform and delete it from the keyring.
   - The `local` platform trusts any `<id>/post.json` in its folder as its own. Two installs pointed at one
     `export_dir` overwrite each other, and a resume after a crash could take the other's export for its own
     (found by the clone test, Dec 9 2026; the default folder is now per install). Fix: an install id in
     the sidecar; `publish` refuses a folder holding another install's post, `reconcile` reports it as not
     found. The id can live in a small file in the settings folder (no database change) or in the database
     (a schema change, which needs the owner's approval).
   - A per-run cap on how many targets one `tick` may publish, so a configuration mistake cannot flood an
     account.
   - A size check before upload against each platform's limit, and paths kept inside the chain's folders.
   - A backup of `chain.db`. It is the memory that prevents double uploads, so losing it should not be
     silent.
   - A configurable OAuth redirect port for when `8765` is taken.
   - Tagged releases with a changelog, and GitHub security advisories enabled.
5. **Per-target options from the command line.** Adapters already read options such as YouTube's
   made-for-kids and AI-content declarations and Pinterest's board, but no command can set them: today
   every YouTube upload declares "no" to both, and Pinterest cannot publish at all. Found while reviewing
   the docs, Dec 9 2026. Something like `add --option youtube.made_for_kids=true`, shown on the review
   screen and covered by the approval. Part of the core, because of YouTube.
6. **Folders of masters.** `videochain add FOLDER --to youtube` adds every video at once (skipping any
   already added, by hash); `catalog` also lists masters published nowhere; `--spread "daily 18:00"` spreads
   a series over the calendar; `approve --next` walks the pending targets one by one.
7. **An MCP server, then plugins for the agents people use.** Today the idea is that an agent can run
   everything, and people use different agents.
   - MCP is an open standard that Claude Code, Codex, Gemini CLI and other agents all speak, so one server
     serves them all. It is one more thin layer over the services, like the command line, with tools to
     add, draft, show, publish, check status and catalog. It holds no logic of its own.
   - On top of it, a plugin for each agent that supports one, starting with Claude Code. A plugin bundles
     the MCP server, a guided conversation that walks a person through creating their developer app on
     each platform (the setup guides, step by step), and the checks that keep keys out of git.
8. **More AI writers.** Today the only AI writer is Claude. The writer is its own layer (`recipe/`), so
   others plug in without touching the engine: OpenAI, Gemini, and a local model through Ollama, which
   costs nothing and sends nothing out. Each keeps the same rules as the Claude writer: one request per
   video, capped in size and per day, its output checked against a schema, and its key in the password
   store.
9. **Agent mode: the person chooses who approves.** Decision 0004 makes a person approve every post. That
   stays the default, but the owner decided on Dec 9 2026 that each person should be able to choose for
   themselves, and that having both options is a plus. Before any code, a decision 0006 records it. The
   shape:
   - **Off by default.** A person turns it on in their own settings file, by hand, for named platforms and
     accounts. No command, flag or MCP tool can turn it on, so an agent cannot grant itself the right
     through the chain. An agent that can edit the person's files could still edit the setting: the
     guard is against mistakes and tools, not against an agent the person lets touch everything.
   - **Scoped.** It can be limited, for example to private uploads only, or to a daily count per platform.
   - **Recorded.** An agent's approval is stored as made by the agent, not by the person, and `status`,
     `show` and the history say so.
   - **Unchanged guarantees.** The digest still binds the approval to exactly what was approved, an edit
     still voids it, publishing still never uploads twice, and the read-back still verifies.
   - **A person can always take it back.** Turning the setting off stops agent approvals at once, and
     anything already approved by an agent but not yet published waits for a person.

