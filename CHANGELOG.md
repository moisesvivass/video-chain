# Changelog

What changed in each version, for the people who use video-chain. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed

- **Your name stays out of what video-chain shows.** Every path it shows you or an agent (the review, the chat card,
  the videos list, errors, `doctor`, the links to exported posts) writes your home folder as `~`, so
  `C:\Users\you\Videos\clip.mp4` reads `~\Videos\clip.mp4`. Your files and settings are not changed.
- **Plainer first steps.** Approving a post that has no text yet says to write its text first, an edited post no
  longer says "approve it again" when it was never approved, and the agent knows it can try the whole flow on
  `local`, a folder on your computer, before any account is connected. The desktop guide starts with the videos
  folder, so you say a video's name instead of copying its path.

### Added

- **TikTok paid promotion.** Say a video promotes your own business (`brand_organic_toggle`) or is a paid
  partnership (`brand_content_toggle`), and TikTok labels it. Every TikTok post now says which, and the approval
  page shows TikTok's consent line, with its Music Usage Confirmation. A paid partnership cannot be private on
  TikTok, so you are told before you approve.
- **A public TikTok account is caught before you approve.** Until TikTok audits your app it posts only from a
  private account. video-chain now asks TikTok which kind yours is when it shows the post, and offers the draft
  or the private account instead of failing after you press Post now.
- **See the post as each app shows it.** The approval page now shows your video inside a phone, the way it will
  look on TikTok, Instagram Reels and YouTube Shorts: your account name, the text cut where the app cuts it, the
  sound line, and who can see it and when, right under the phone. Switch between the networks with the buttons
  above it. Point at the phone, or press Hide the app's buttons, to see the bare video and its controls. A TikTok
  draft shows as a draft. Still no script on the page.
- **A calmer approval page.** The page is centred, with the video in a dark panel instead of half the screen of
  blurred colour. The post's text sits in its own box, and what it declares is a clear list under its own label. The
  page names the video by its file name only, never the folders around it.

- **Approve from your phone.** With `videochain-mcp --phone-host NAME`, a phone you pair once (a QR code on this
  computer) shows what waits for your yes and approves it, through your own Tailscale network. A leaked link opens
  nothing, and each approval records where it was given. See `docs/agents/phone.md`.
- **An agenda for agents that work on their own.** The `agenda` tool (and `videochain agenda`) says in one read
  which videos in your videos folder are new, which posts wait for your yes, which are on their way, what only you
  can settle and what went out, each with its next step. With `since`, a routine hears each ending once. Agents are
  told never to open an approval page when nobody is there to answer it.
- **Output read by another program is UTF-8.** On Windows, an agent running a `videochain` command used to get
  accents and emoji in the local code page ("subi? Claude ??"); it now gets them whole. A console is unchanged.
- **A setup page.** Ask "Set up video-chain" and a page opens in your browser. For each network it shows where you
  stand, walks you through getting its two keys, and connects it when you paste them and press Connect. The keys go
  straight to your computer's password store, never into the chat, and you no longer quit and reopen Claude or
  clear the secret by hand. YouTube now uses Google's Personal mode: no consent screen to fill in, no "unverified
  app" warning, and no sign-in that runs out after 7 days.

- **TikTok drafts.** With `inbox` set, the video goes to your TikTok app as a draft and you post it there, public if
  you like, without setting your account to private. Connecting TikTok now also asks for the `video.upload` scope.
- **Agents that ask only for an address can sign in.** Claude, Claude Duet and Meta Muse connect to HTTP mode
  with OAuth. A video-chain page opens, you type the key you made for that agent, and you press Allow. The key is
  tied to the agent's site. Revoking it ends the sign-in at once.
- **Keys that only look.** `videochain agents add NAME --read-only` makes a key for an agent that only answers
  questions: it sees what is planned and how each post ended, and cannot add, change, approve or send anything.
  It is the key for an agent that reads comments or emails from strangers.
- **Running with nobody watching.** The Claude Code guide lists the tools to allow for an unattended
  `claude -p` run, job by job.
- **Connect agents in the cloud in one step.** `videochain-mcp --tunnel` starts HTTP mode and your tunnel
  (ngrok or Tailscale Funnel; Cloudflare's quick tunnel for a try), sets its public address by itself and prints
  the connector address to paste into Claude, Duet or Muse. Closing it closes the tunnel. Your tunnel's own login
  stays in that program.
- **Approve in the agent's chat.** `videochain agents trust NAME` lets an agent you trust show you the approval
  card in its own chat, on your phone or anywhere. Other agents keep the page on your computer.
- **Instagram paid partnership.** Set `is_paid_partnership` and Instagram shows "Paid partnership" on the Reel.
  Every Instagram post now says on the approval page whether it is a paid promotion.

### Fixed

- **An Instagram Reel that went out without its text says so at once.** Instagram can publish a Reel and drop its
  text or tags. video-chain now tells you right away what is missing and how to add it in the app, instead of
  finding it half an hour later.
- **See your posts inside the chat (prototype).** In a chat app that shows MCP Apps (Claude on the web and the
  desktop app, ChatGPT, VS Code, Goose), `show` draws a card with the video's post on each network, and `status`
  draws a dashboard of every post. Other apps get the same text as before. The card does not approve: its button
  only tells the agent you are ready, and you still approve on the approval page or card.

### Security

- **Agents can sign in by their own address** (Client ID Metadata Documents, the way MCP asks agents to register
  since 2026-07-28; open registration stays for older agents). video-chain fetches the agent's document only
  from a public https site, at the address it checked, with no redirects and a 5 KB cap.
- Every answer to an agent's sign-in now names video-chain as its issuer (RFC 9207, asked for by MCP since
  2026-07-28), and the sign-in metadata says so. Agents that check it can no longer be handed a code from
  another server.

## [0.3.0] - 2026-12-11

### Added

- **No ffmpeg to install.** video-chain reads videos by itself, so the desktop extension needs no terminal at all.
- **A new approval page.** Your video fills half the page, over its own colours. Next to it, for each network: your
  account by its real name, who can see the post, when it goes out, and everything it declares (made for kids, AI-made,
  paid promotion) in plain words. It works on a phone-sized window and in dark mode.
- **The page follows your posts.** After you press Post now, the same page shows each network until the post is out,
  with a button to see it. You no longer go back to the chat for the links.
- **You are told before you approve** when you are signed out of a network, not after.
- **The page waits for you for an hour**, instead of 15 minutes. Its button wakes up one second after it opens, so a
  click meant for something else posts nothing.
- `evals/run.py` measures how well an agent posts a video, on pretend networks.
- **Scheduled Instagram and TikTok posts go out at their time** while your chat app is open. Before, they waited
  for the next chat.

### Changed

- **Errors in plain words.** When a post does not go out, the approval page says why in one plain sentence with
  the one thing to do next. The network's own words, codes and addresses are folded under Details, and agents
  get both.
- **One page for all networks.** A video for YouTube, Instagram and TikTok is approved once. Switch a network
  off to leave it out.
- **The pages speak plainly.** They show your post, where it goes, who sees it and one button, with no technical
  words. The agent is told to talk the same way.
- **Approving on the page posts it.** You no longer go back to the chat to ask for it.
- **The agent needs far fewer steps.** In our tests with Claude Sonnet, a video for three networks went from 13 calls
  to 4, and the page opened after 14 seconds instead of 25.
- For agents: `add` takes each network's text, so `draft` is gone; `approve` opens its page again, so `approval_page` is
  gone; `publish` takes a list of targets. The command line is the same.
- The timezone can be left empty: video-chain uses your computer's.
- Connecting tells you the name of the account it connected, and follows you if you signed in to another one.
- A public TikTok post is refused before you approve it, because TikTok only takes private posts from a personal
  app. If TikTok audited yours, set `audited_app`.
- On a Mac, the guides now ask for Apple silicon (M1 or newer) and macOS 14 or newer.

### Fixed

- **A post approved for one account is never sent to another** you connected afterwards.
- Two posts approved one after another both go out.
- Adding another network to a video no longer undoes the text you already had for the first one.
- With a wrong client secret, the sign-in tab no longer says "Connected", and Instagram's error now says what to do.
- The guides describe what happens today: Google's "Access blocked" page, how long the page waits, and the
  command that adds video-chain to Claude Code by hand, which did not work as written.

## [0.2.2] - 2026-12-11

### Fixed

- **A paused post no longer goes out weeks later.** An approval lasts a week, also for a post that paused. After
  that, video-chain asks you again.
- **A paused post can be cancelled.** If part of it had already been sent, you are asked to check the network.
- **A cancelled video can be added again.** It starts over with the new settings and a new approval. Before, it
  looked added but could never go out.
- **A video you moved or renamed can be added from its new place,** and your approval still holds.
- **A YouTube video that was checked late is no longer called failed,** which could lead to a second copy.
- **An Instagram Reel that lost its caption is no longer called verified.**
- **"Is this post on the network?" takes an Instagram link,** checks the post before it believes the answer, and
  lets you correct a wrong link.
- A post that a network keeps "processing" for more than a day asks you to check it.
- `tick` answers the chat within a minute while a large upload goes on.
- Fewer network hiccups end with a question for you: a connection that never opened is tried again.

### Changed

- The approval page says when the post goes out, and your approval is the only yes needed. The agent no longer
  asks "publish now?" after it.

## [0.2.1] - 2026-12-10

### Security

- **A key for an agent in the cloud can no longer approve.** In 0.2.0 a program holding an agent key could
  accept its own approval card over HTTP mode and publish. Over HTTP, approvals now always open the page on
  your computer, only videos in your videos folder can be added, and signing in to a network is refused. If
  you use HTTP mode, update.

### Changed

- **You approve on the page in your browser, in every app.** A card in the chat is answered by the app, so it
  is now off unless you start the server with `--approval-cards`.

### Fixed

- **The approval page accepts its own button.** In 0.2.0 a browser's Approve and Not now were both refused with
  "This approval must come from its own page", so nothing could be approved there.
- **The Claude Desktop extension turns on after you install it.** In 0.2.0 it stayed off until its settings
  form was saved, even with nothing to fill in.

## [0.2.0] - 2026-12-10

The first version a creator can install and use from a chat, with no terminal.

### Added

- **A Claude Desktop extension** (`video-chain.mcpb`), attached to each GitHub release. Install it, enter
  your apps' keys in its settings form, and use video-chain from the chat.
- **A Claude Code plugin**: `/plugin install video-chain --marketplace moisesvivass/video-chain`.
- **Approval in the chat or in the browser.** `approve` shows the exact post in an approval card when the
  chat app can, and otherwise opens an approval page in your browser with the video. Only you can answer.
- **HTTP mode for agents in the cloud** (Claude Duet and custom connectors, Meta Muse, Grok and others):
  `videochain-mcp --http` behind one revocable key per agent (`videochain agents add|list|revoke`), with a
  rate limit and an audit log.
- **A videos folder** (`~/Videos/video-chain`): the `videos` tool lists it, so an agent that cannot see your
  files picks the video by name.
- **No dead ends from the chat**: `tick` sends scheduled posts and checks published ones; `resolve` and
  `accept` ask you on a page in your browser when a post is uncertain or came out different.
- Setup and connecting from the chat (`setup`, `connect`).
- Guides: getting started, one guide per agent, troubleshooting, privacy policy, and how a release is made.

### Changed

- Sign-in and large uploads keep going in the background when the chat app stops waiting; asking again
  shows the result.
- The command line and the extension share one sign-in flow.
- Messages use the settings form's own labels and name no terminal command.

### Fixed

- Sign-in no longer writes to the MCP channel (it broke the connection).
- ffmpeg is found in its usual install folders, and runs without credentials in its environment.
- A mistyped timezone can no longer lock the install.
- A client ID changed in the form is also used to renew tokens.
- A video path pasted with quotes is accepted.

### Security

- The approval page is served on 127.0.0.1 only, at a one-time address the agent never sees. It accepts an
  answer only from its own page, checks Host against DNS rebinding, and runs no scripts.
- Releases carry a SHA-256 checksum; the bundle ships an allowlist of files and is checked for anything
  that must never ship.
- Tests can no longer open the real browser or read the real keyring of the machine that runs them.

## [0.1.0]

The first version: add, draft, show, edit, approve, publish, retry, cancel, resolve and accept, from the
command line or an MCP agent, for YouTube, Instagram, TikTok, Facebook, Pinterest and a local export.
