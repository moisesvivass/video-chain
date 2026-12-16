# Roadmap

## The goal

From one finished video, recorded or made with AI, the chain publishes it on the networks the person
chooses, with the settings of each network, through each platform's official API. No paid scheduling app
sits in the middle. The owner set this goal on Dec 9 2026.

Three rules shape the work:

1. **The owner's own problem first.** The first user publishes on YouTube, TikTok, Instagram and Pinterest
   (not Facebook). Phase 1 covers the first three; Pinterest was set aside on Dec 9 2026 (step 4). Everything is tested on the `moitesting` test accounts, never on a real creator's
   account. If it serves others later, scaling is decided then.
2. **Run by an agent.** The main way to use it is to ask an agent (Claude Code, Codex, Gemini CLI) through
   the chain's MCP server: "publish this video on my networks". The command line stays as the
   engine's own interface, for scripts and for people who prefer it.
3. **Done well.** Secure, with limits, tested, and honest about what works. It has to hold up when shown to
   an employer or to other creators.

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

**How new ideas are handled.** Whatever comes up along the way is written under [Parked](#parked) with its
date, and the current step carries on. Work stops for it only when it breaks the current step or is a
security problem.

### Phase 1: one video, three networks, from an agent

1. **Per-target options.** Adapters read options such as YouTube's made-for-kids and AI-content
   declarations and Pinterest's board, but nothing could set them, so every YouTube upload declared "no" to
   both and Pinterest could not publish at all. Built Dec 9 2026: defaults per network in the settings file,
   `--option` on `add` and `edit`, shown on the review screen, covered by the approval, and an unknown name
   refused instead of ignored. Done when: a private test upload to the YouTube test channel shows the
   declaration chosen, and changing an option after approval voids the approval.
2. **Instagram, live.** A Facebook Page on the test account, created only because the API needs one to
   upload a file directly (decision 0003); nobody uses the Page. Done when: a test Reel is published and
   verified on the test Instagram account. Done Dec 9 2026: a Reel published and verified on @moitesting, then deleted
   (test posts are removed once verified).
   The live run fixed three things: the Meta guide now has the real screens (permissions per use case,
   the Website platform), the login page says what Meta answered instead of a bare error, and a video
   added for Instagram is public there by default instead of being refused at approval.
3. **TikTok, live, in its sandbox.** Posts stay private until TikTok audits the app. Done when: a private
   test post is published and verified on the test TikTok account. Done Dec 9 2026 in a Sandbox: the
   private post appeared on @moitesting behind the lock, then was deleted. The live run fixed three
   things: the refusal for a public account now says how to make it private, a new `retry TARGET`
   command tries a failed target again, and a verification says what it could compare (a private TikTok post
   can't be read back, so `checked nothing`).
4. **Pinterest: set aside on Dec 9 2026.** With Trial access everything an app creates is a Sandbox
   entity, and Pinterest's Sandbox cannot create video Pins, so a video Pin can't be tested at all before
   Standard access. Standard needs a recorded demo and a manual review, and Trial approval alone took a long
   time for the first user. That is friction for anyone, so phase 1 goes ahead with YouTube, Instagram and
   TikTok. The Pinterest code stays, tested against a simulated API; see Parked.
5. **The MCP server.** One more thin layer over the services, like the command line, with no logic of its
   own: tools to add, draft, edit, show, publish and check status. MCP is an open standard, so one server
   serves Claude Code, Codex, Gemini CLI and others. A person still approves. Done
   when: an agent takes one video onto the three test accounts, and a person approves each target.
   Built Dec 9 2026 (`videochain-mcp`, on the official MCP Python SDK 2.x): at first seven tools over the
   same calls as the command line, with no `approve` tool. Tried with Claude Code on the `local` platform:
   asked only to "publish this video", it added, drafted and showed the post, then stopped and told the
   person to run `videochain approve` themselves; once the person had approved, it published and the post
   was verified. The run on the three test accounts is still to do.
   Changed Dec 10 2026: the server now has sixteen tools (`setup`, `connect`, `status`, `show`, `videos`,
   `add`, `draft`, `edit`, `approve`, `approval_page`, `publish`, `tick`, `resolve`, `accept`, `retry`,
   `cancel`). `approve` shows the person the exact post on an approval page in their browser (a card in the
   chat is opt-in), and only the person can answer
   ([decision 0006](decisions/0006-approval-in-chat-or-browser.md)). `resolve` and `accept` ask the person on
   the same kind of page. Agents in the cloud reach the tools over HTTP mode, with one key per agent.
   Changed Dec 11 2026: fourteen tools. `add` takes each network's text, so `draft` went; `approve` reopens its own
   page, so `approval_page` went; `publish` answers for every network at once. `evals/run.py` measures it.
6. **Seeing it inside the agent.** A preview of each network's post (title, text, visibility, time) and the
   approval, shown in the conversation. First check which agents support MCP's interactive interfaces (MCP
   Apps) today; if none does well enough, the preview is plain text and the approval stays in the
   terminal. Done when: the owner reviews and approves the three targets of one video without reading a
   settings file.
   Dec 10 2026: the approval no longer needs the terminal. It is an approval page in the browser with the
   video preview; a card in the chat (MCP elicitation) is opt-in, because the app answers it. A preview inside the chat (MCP Apps) is still open.
   Dec 12 2026: a first version of the preview inside the chat. Checked that day: Claude (web and desktop,
   public preview), ChatGPT, VS Code and Goose show MCP Apps; no source says whether Claude Duet or Meta Muse
   do (Duet uses the connectors of the person's Claude account; Muse takes remote MCP servers over HTTP). `show`
   names a post card (`ui://video-chain/post-card`): one still of the video and each network's post as it goes
   out. `status` names a dashboard (`ui://video-chain/dashboard`). Both answers keep their full text for apps
   without screens. The card never approves; its button sends one sentence to the chat, and the approval stays on
   the page or the elicitation card. Still to try live in Claude, and on a phone.
7. **The end-to-end test and the demo.** One video, three networks, from the agent, everything verified and
   nothing uploaded twice. It is recorded as a short demo video. Done when: the run passes and the demo
   exists.
8. **Opening TikTok to the public.** Apply for TikTok's Content Posting audit, using the demo. Before
   applying, check the chain against TikTok's content
   sharing guidelines (for one, the person picks each post's privacy from the options the account offers,
   with nothing chosen for them). The apps first need a real identity: a name, icon, terms and privacy
   pages that fit anyone who connects an account, since the test apps are named after the test account
   (`moitesting`) and their consent screens show it. The test accounts stay for testing only; a real
   account, of any topic, gets its own settings folder and connects with `connect`. Done when: it is
   submitted; the answer is outside our control.

### Phase 2: after the three networks work

In this order unless the owner decides otherwise.

1. **Agent mode: the person chooses who approves.** Decision 0004 makes a person approve every post, and
   that stays the default. The owner decided that each person should be able to choose. First a new
   decision record, which the owner approves; then the code. (Number 0006 went to the approval card and
   page on Dec 10 2026, which keeps a person approving every post.) Off by default and turned on only by hand in
   the settings file, for named platforms and accounts; scoped (for example private uploads only, or a
   daily count); recorded as the agent's approval; and revocable at once. The digest, the single upload and
   the read-back stay exactly as they are. An agent can tighten its rules but never loosen them.
2. **A profile that learns the person's style.** A short first conversation (networks, language, a few
   captions they like) gives a style file the drafts follow. When the person corrects a draft, the agent
   offers to remember the correction. The profile is plain text on the person's computer, which they can
   read and change, and it learns style and habits only, never permissions.
3. **Folders and calendars.** Adding a whole folder at once (skipping videos already added) and spreading
   a series over the calendar ("Tuesdays and Thursdays at 18:00").
4. **Security gaps from the Dec 9 2026 review**, each a small branch with tests. Any of them that turns out
   to touch Phase 1 moves into it.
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
5. **A Claude Code plugin** that bundles the MCP server and walks a person through creating their developer
   apps, for creators other than the owner. Started Dec 10 2026, together with a Claude Desktop extension
   (`video-chain.mcpb`) for people who do not use a terminal, and an HTTP mode for cloud agents.
6. **More AI writers:** OpenAI, Gemini, and a local model through Ollama. The writer is its own layer
   (`recipe/`), so they plug in without touching the engine, under the same rules as the Claude writer.

## Parked

Ideas and gaps found along the way, with their date. Each one is either moved into the plan by the owner or
dropped. Nothing here is worked on while it is parked.

- Dec 9 2026: make the CI job names required status checks on `main`, and consider requiring actions
  pinned to a commit (`sha_pinning_required`).
- Dec 9 2026: learning from results (which videos got more views) needs read access to each network's
  statistics, which is another permission.
- Dec 9 2026, decide before step 8: does each person keep using their own developer apps, or does
  video-chain get shared, audited apps so a newcomer only connects their accounts? Today someone who finds
  the project can try it only by creating a developer app per network (two to three hours for three
  networks), which loses many people who are not technical. Since Dec 11 2026 the desktop extension needs
  no terminal at all, but it still needs the developer apps. Shared apps are far
  easier to start with but make the chain a hosted product: a server, platform reviews, and holding other
  people's tokens. Either way needs a decision record replacing 0005. The repository is public now.
- Dec 9 2026: Pinterest, live. Needs a test-account app with Trial access (Pinterest's approval is slow),
  then Standard access (a recorded OAuth demo and a manual review) before any video Pin can be tested. With
  it: show the person's Pinterest boards and their ids, so nobody has to look an id up.
- Dec 9 2026: adding a video that is already there keeps its targets as they were, so new `--option`,
  `--visibility` or `--at` values for those platforms are silently ignored. Say so and point to `edit`.
- Dec 9 2026: Meta recommends Unified Login for new Instagram integrations and lists the setup with
  Facebook Login, the one the chain uses, for existing Page-linked integrations. It still works. Look
  again before asking Meta for App Review.
- Dec 9 2026: Claude's new Explore page lists artifacts people share. A video-chain dashboard as an
  artifact could be the visual part (step 6) and a way for others to find it. Check first whether an
  artifact can talk to the local MCP server.
- Dec 9 2026: check whether a Reel published by an app in development mode is visible to other people.
- Dec 9 2026: a usual visibility per network in the settings file (TikTok public, YouTube private), so
  nobody types `--visibility` for each video. Matters once TikTok is audited.
- Dec 9 2026: decide which email address commits use (the GitHub noreply address keeps the personal one
  out of the public history).
