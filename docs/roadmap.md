# Roadmap

## The goal: a chain an agent can run

The chain under `src/` is the engine: the gate, intents, checkpoints and adapters. It must stay that way.

People increasingly get work done by asking an agent (Claude Code, Codex, Gemini CLI and the ones that come
next) rather than by learning a new program. So the main way to use video-chain will be through an agent: the
person says "publish the videos in this folder on YouTube, Tuesdays and Thursdays at six", and the agent does
the work through the chain's MCP server, asking the person only for what only a person can decide. The owner
set this direction on Dec 9 2026: without it, nobody would use the chain, not even the owner.

That shapes every step below. Each new feature is designed first as something an agent can call, with clear
inputs, clear results and errors that say what to do next, and only then given a command-line form. The
command line stays as the engine's own interface, for scripts and for people who prefer it. A local app with
screens is no longer the goal; it waits until people ask for it.

Every item below comes from a real run on test accounts (Dec 9 2026: the first private YouTube upload). Each
one is what a person actually struggled with, not a guess.

## Friction seen in the first real run

| What happened | What the chain should do instead |
|---|---|
| Each new PowerShell window needed `cd` and `$env:VIDEOCHAIN_HOME` again, and commands run from a button started in the wrong folder (`program not found`). | One app to open. No folders or variables to set. |
| The client ID had to be typed into `config.toml` by hand. The first editor that opened showed an empty file. | A setup screen with one field per value, checked as it is entered. |
| The client secret went into a hidden terminal prompt. A bad paste gave a bare `HTTP 401`. | A paste field that checks the format (`GOCSPX-…`) before saving. Fixed in the engine: the error now says to use `--new-secret` (checked live against Google's token endpoint: a fake secret gives `invalid_client`, and the real secret with a made-up code gives `invalid_grant`, "connect again"). |
| `approve` waited for a typed code, and the next command ran before it was confirmed. | One screen: the exact post, and an Approve button. |
| After the upload, `publish` refused a target that was processing ("processing, not approved"). The way forward was `tick`, which nothing pointed to. | Progress shown live until the post is confirmed. Fixed in the engine: `publish` now continues a target in progress and verifies it (checked live: a second private upload went from processing to verified with a second `publish`). |
| The private video did not show on the channel page, which looked like a failure. | Show where the post is (Studio link) and that it is private. |
| Setting up the Google project took many console screens, including public home, privacy and terms pages. | A guided checklist per platform, with links that open the right screen and the values to paste. |

## The plan

Agreed with the owner on Dec 9 2026. The steps are done in this order, one branch and one pull request
each, tested on the `moitesting` accounts. A step is done when its "done when" is true, not before.

**How new ideas are handled.** Whatever comes up along the way (a gap, an idea, a nicer wording) is written
under [Parked](#parked) with its date, and the current step carries on. Work stops for it only when it breaks
the current step or is a security problem.

### Phase 1: the core, on YouTube, run by an agent

No other platform is connected until this phase is done.

1. **Per-target options.** Adapters already read options such as YouTube's made-for-kids and AI-content
   declarations, but nothing can set them, so every YouTube upload declares "no" to both. Options become
   part of adding a video (`add --option youtube.made_for_kids=true`), shown on the review screen and
   covered by the approval. Done when: a private upload to the test channel shows the declaration chosen.
2. **The MCP server, over what exists today.** One more thin layer over the services, like the command
   line, with no logic of its own: tools to add, draft, edit, show, publish, check status and catalog.
   MCP is an open standard, so one server serves Claude Code, Codex, Gemini CLI and others. Approving is
   not a tool. Done when: an agent takes one video from add to published on the test channel, and a
   person approves it in the terminal.
3. **Folders of masters.** Adding a folder adds every video in it at once and skips any already added (by
   hash), from the MCP server and from `add FOLDER`. `catalog` also lists masters published nowhere.
   Done when: a folder of three test videos gives three posts, and adding it again adds nothing.
4. **Spreading a series over the calendar.** The person gives a rhythm ("Tuesdays and Thursdays at 18:00")
   and the chain gives each video its own date, shown before anything is approved. Done when: the three
   test videos are scheduled on YouTube on three different dates.
5. **Approving many posts calmly.** `approve --next` walks the pending targets one by one, so a person can
   approve a series in one sitting without a flag that skips the check. Done when: the three test videos
   are approved in one sitting, each one read before it is approved.
6. **Agent mode: the person chooses who approves.** Decision 0004 makes a person approve every post, and
   that stays the default. The owner decided on Dec 9 2026 that each person should be able to choose for
   themselves. First a decision record, 0006, which the owner approves; then the code.
   - **Off by default.** A person turns it on in their own settings file, by hand, for named platforms and
     accounts. No command, flag or MCP tool can turn it on, so an agent cannot grant itself the right
     through the chain. An agent that can edit the person's files could still edit the setting: the guard
     is against mistakes and tools, not against an agent the person lets touch everything.
   - **Scoped.** It can be limited, for example to private uploads only, or to a daily count per platform.
   - **Recorded.** An agent's approval is stored as made by the agent, and `status`, `show` and the history
     say so.
   - **Unchanged guarantees.** The digest still binds the approval to exactly what was approved, an edit
     still voids it, publishing still never uploads twice, and the read-back still verifies.
   - **A person can always take it back.** Turning the setting off stops agent approvals at once, and
     anything approved by an agent but not yet published waits for a person.

   Approving becomes an MCP tool only when agent mode is on. Done when: with it on for private YouTube
   uploads, an agent approves and publishes a test video; with it off, the same call is refused.
7. **A Claude Code plugin.** It bundles the MCP server, a guided conversation that walks a person through
   creating their developer app (the setup guides, step by step), and the checks that keep keys out of git.
   Plugins for other agents follow the same pattern when those agents support them. Done when: a person
   with a fresh clone installs the plugin and reaches a connected YouTube account by talking to the agent.
8. **The core acceptance test.** An agent takes a real folder of test videos, drafts them, spreads them over
   the calendar, has them approved (by a person, and once more in agent mode), publishes them and verifies
   them on the test channel. Done when: that run ends with every video verified and nothing uploaded twice.
   The core is then finished.

### Phase 2: after the core

In this order unless the owner decides otherwise.

1. **Security gaps from the Dec 9 2026 review**, each a small branch with tests. Any of them that turns out
   to touch the core moves into Phase 1.
   - `videochain disconnect <platform>`: revoke the token at the platform and delete it from the keyring.
   - The `local` platform trusts any `<id>/post.json` in its folder as its own. Two installs pointed at one
     `export_dir` overwrite each other, and a resume after a crash could take the other's export for its own
     (found by the clone test; the default folder is now per install). Fix: an install id in the sidecar;
     `publish` refuses a folder holding another install's post, and `reconcile` reports it as not found.
     The id can live in a small file in the settings folder (no database change) or in the database (a
     schema change, which needs the owner's approval).
   - A per-run cap on how many targets one `tick` may publish, so a configuration mistake cannot flood an
     account.
   - A size check before upload against each platform's limit, and paths kept inside the chain's folders.
   - A backup of `chain.db`. It is the memory that prevents double uploads, so losing it should not be
     silent.
   - A configurable OAuth redirect port for when `8765` is taken.
   - Tagged releases with a changelog, and GitHub security advisories enabled.
2. **TikTok and Pinterest real tests** on the `moitesting` accounts, the same way as YouTube. Pinterest
   needs the per-target options from Phase 1 to choose a board.
3. **Instagram without a Facebook Page.** Paused. Instagram Login needs the video at a public URL (see
   decision 0003). Options and costs to be brought to the owner before any code.
4. **More AI writers.** Today the only AI writer is Claude. The writer is its own layer (`recipe/`), so
   others plug in without touching the engine: OpenAI, Gemini, and a local model through Ollama, which
   costs nothing and sends nothing out. Each keeps the same rules as the Claude writer: one request per
   video, capped in size and per day, its output checked against a schema, and its key in the password
   store.
5. **A local app with screens**, only if people ask for it. It would call the same services, so nothing in
   the engine is duplicated.

## Parked

Ideas and gaps found along the way, with their date. Each one is either moved into the plan by the owner or
dropped. Nothing here is worked on while it is parked.

- Dec 9 2026: make the CI job names required status checks on `main`, and consider requiring actions
  pinned to a commit (`sha_pinning_required`).
- Dec 9 2026: decide which email address commits use (the GitHub noreply address keeps the personal one
  out of the public history).
