# Security

video-chain runs on your own computer, with your own developer apps. There is no server and no account
of ours in the middle. This page says what it protects, how, and where the limits are.

## Your keys and tokens

When you connect a platform, you paste its client secret once, and the chain receives access tokens from
the platform. All of these are kept in your operating system's password store: Windows Credential Manager,
the macOS Keychain, or the Secret Service keyring on Linux, under the name `video-chain`.

Some Linux servers have no password store. There the chain falls back to a file, `secrets.json`, in the
settings folder, readable only by your user. `videochain doctor` tells you which of the two is in use. A
file is weaker than a password store, because anything that can read your files can read it.

The chain is built so that a key is hard to leak by accident:

1. It never accepts a key as a command-line argument, because your shell keeps a history of those.
2. It never writes a key to the settings file, the database, a log or an error message. The test suite
   checks this by planting a fake key and searching every output for it.
3. It refuses to start if its settings file contains something that looks like a key. It tells you which
   line, without printing the value.
4. It refuses a settings folder that git would upload. `init` puts a `.gitignore` file in that folder that
   tells git to ignore everything in it, so it stays safe even inside a repository.
5. When you paste a client secret, the chain checks it first. An empty value, one with spaces, or the
   client ID pasted by mistake is refused. The secret is saved only after the platform has accepted it.

If a secret was ever shared, pasted somewhere public or committed to git, revoke it in the platform's
developer console and create a new one. Deleting it from a file, or even from git's history, is not enough,
because someone may already have a copy.

Signing in to a platform uses a small temporary web server on your own computer, at
`http://localhost:8765/callback`. It accepts only the answer to the sign-in it started (it checks a random
`state` value), then closes. Where the platform supports it, the sign-in also uses PKCE, which makes an
intercepted answer useless to anyone else.

## What gets published

Nothing is published without a person's approval of that exact version. The approval is tied to a
fingerprint of the file, the text, the account, the visibility and the time, so any change cancels it.

The review screen shows only the fields the network receives: Instagram and TikTok take the text alone, so
a title or tags are listed as not sent. A title, tag or option with a line break or an invisible character
is refused, so whoever writes the draft cannot fake a line on the screen. Anything shown that came from a
network, such as an error, has its control characters written out instead of obeyed.

There are three ways to approve, and each one takes the answer from a person
([decision 0006](docs/decisions/0006-approval-in-chat-or-browser.md)).

**In a terminal.** `videochain approve` needs an interactive terminal and a code typed by hand. That stops
scripts and coding agents from approving by accident, or because some text they read told them to. It is a
strong speed bump, not a lock: a program that controls your terminal could still type the code. Keep that in
mind if you let an agent run commands on your computer unattended.

**On an approval page in the browser.** This is the default. Through the MCP server (`videochain-mcp`), the
`approve` tool does not approve anything by itself: it opens a page in the person's browser on this computer
(`http://127.0.0.1:<port>/...`). It shows the video and the
same review screen, with two buttons: Post now, and Not now. Pressing Post now sends that exact post right away
(or at its time), so it is the last question you are asked. The page is served only on the loopback address,
so it cannot be reached from the network. When a video goes to several networks, the page shows every post in
full, and each is approved by its own digest: one that changed is refused, and one you switch off is left out. Rules 1 and 2 under "Where it is going" apply to it. The tool
never accepts an approval as an argument, so the model has no value it could send in place of the person's
click.

**On an approval card in the chat, only if you turn it on.** Started with `--approval-cards`, the server asks
the chat app to show a card (MCP form elicitation) instead of opening the page. Know what that rests on: the
card is answered by the app, not by you directly, and an app or a hook can be set to accept it with nobody
there. Turn it on only in an app you trust to wait for you. Only an accepted card with the box ticked
approves, and only the exact post on it. An agent that connects over the network gets a card only if you
trust it with one (`videochain agents trust NAME`). Its app then shows you the card in its chat, wherever you
are. Give that only to an agent whose app never answers cards by itself.

All three rest on the person being the one who answers. A chat app built to answer cards on its own, or a
program that controls your browser or your terminal, could approve without you. Use video-chain with chat
apps and agents you trust, as you would with any app that can post for you, and do not let an agent drive
your browser while an approval is open.

## Agents that connect over the network (HTTP mode)

By default the MCP server talks only to the app that started it, on this computer. `videochain-mcp --http`
also serves it over HTTP on `127.0.0.1`, for agents that cannot start a local program. Every request must
carry an agent key that you make with `videochain agents add NAME`: one key per agent, each revocable alone
with `videochain agents revoke NAME`, and stored only as a SHA-256 fingerprint. Treat a key like a password:
anyone who holds it can list your posts and the videos in your videos folder, add one of those videos, write
and change drafts, cancel a post that has not gone out, open approval pages on your computer, and publish what
you have approved. It cannot approve unless you trusted that agent with cards, and it cannot sign in to a
network or reach a file outside the videos folder. (In 0.2.0 any key could approve by answering its own card:
use 0.2.1 or later.) Each key is rate limited, and every
request is written to `agent-audit.log` without keys or content.

A cloud agent can reach it only if you open a tunnel from the internet to that port yourself. That is your
decision, and it widens who can reach the server. Close the tunnel when you are done. The approval still
happens on your own computer, and no key can approve a post. The guide is
[docs/agents/http-mode.md](docs/agents/http-mode.md).

Client IDs and secrets entered in a desktop app's extension settings reach the server as environment
variables. They never pass through the chat. A secret is moved into the OS keyring the first time the
network accepts it.

An upload is never started twice for the same approval. When the chain cannot tell whether a post went
out, it stops and asks you to check.

## Approving from a phone

With `--phone-host`, a paired phone approves posts from its own page, through the person's Tailscale network
([guide](docs/agents/phone.md), [decision 0007](docs/decisions/0007-approval-from-a-phone.md)). The page has its
own port, works only with a paired phone's key (an `HttpOnly`, `Secure`, `SameSite=Strict` cookie), refuses
requests that did not come through Tailscale Serve, and takes a form only from its own origin. Phones are paired
and removed only from the computer itself, with a QR code that works once for five minutes. A program already
running on the computer as the person could pair a phone; the list of paired phones shows it.

## Costs

The platform APIs the chain uses are free. Each has daily limits, and when one is reached the chain pauses
until it resets instead of failing.

The Claude writer is the only part that costs money, and it is optional. It sends one request per video,
with at most four small still frames, limits the size of the answer, and stops after a set number of drafts
a day (`DAILY_CAP` in `services/draft.py`). Give its key its own Anthropic workspace with a monthly spend
limit, so a mistake can never cost more than you decided.

## If many people install it

Each person uses their own developer apps, keys and quotas, on their own computer (decision 0005). So one
person's leak or abuse affects only their own app, and there is no central store of everyone's tokens to
attack.

What does grow with the number of installs is the harm a bad change in this repository could do, so the
repository itself is guarded:

1. `main` changes only through pull requests that pass a review and continuous integration. The checks
   scan the whole history for leaked keys (gitleaks), look for known vulnerabilities in the locked
   dependencies (pip-audit), and run the tests on Windows, macOS and Linux.
2. Dependencies are locked to exact versions with their hashes (`uv.lock`), the CI actions are pinned to
   a specific commit, and Dependabot proposes updates as pull requests that go through the same checks.
3. The chain never updates itself and never sends usage data anywhere.

Changes reach people as tagged releases with a [changelog](CHANGELOG.md). The desktop extension is the
file `video-chain.mcpb` attached to each release. Install a release instead of whatever is on `main` that
day, and download the extension only from this repository's
[releases page](https://github.com/moisesvivass/video-chain/releases).

## Where it is going

The roadmap keeps open a small app with screens, served from your own computer on top of the same engine,
if people ask for it. The approval page is the first such screen. Anything served to your browser follows
these rules before it ships:

1. It will be reachable only from your own computer (`127.0.0.1`), never from your network.
2. It will check that each request really comes from its own page, not from another website open in your
   browser. In practice: it checks the `Host` header (against DNS rebinding), requires a session token
   created when the app starts, and adds a CSRF check to every action that changes something, approving
   above all. It will not allow other sites to call it (no wildcard CORS).
3. A secret will be typed into a field that sends it straight to the password store. It will never be kept
   in the browser, sent back to the page, or logged.
4. Text written by AI will only ever be a proposal. It will never trigger an action, and anything it reads
   from other people is treated as content, never as instructions.

A hosted version, run on a server for many people, is not planned. If it is ever considered, it will be a
new decision with its own security review: each person's data kept apart, tokens encrypted at rest, limits
per person and per address, and a way to delete your data.

## Reporting a problem

If you find a security problem, report it privately, and do not open a public issue or pull request for it.
This repository is public, so anything written in an issue is visible to everyone.

Use GitHub's private vulnerability reporting: on the
[repository page](https://github.com/moisesvivass/video-chain), open the **Security** tab, then press
**Report a vulnerability**. Only the maintainer sees the report. If that button is not shown, contact the
author through [their GitHub profile](https://github.com/moisesvivass) and say only that you have a security
report, with no details, until a private channel is agreed.

Say what you found, how to reproduce it, and which version or commit you used. Never include tokens, keys or
links to private videos in a report.
