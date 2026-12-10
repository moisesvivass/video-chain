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

`approve` needs an interactive terminal and a code typed by hand. That stops scripts and coding agents from
approving by accident, or because some text they read told them to. It is a strong speed bump, not a lock: a
program that controls your terminal could still type the code. Keep that in mind if you let an agent run
commands on your computer unattended.

Through the MCP server (`videochain-mcp`), the `approve` tool does not approve anything by itself. It asks
the chat app to show the person an approval card (MCP form elicitation) with exactly what the review screen
shows, plus the start of the approval fingerprint. The answer comes from the person, through the app's own
interface, and the AI model cannot give it. Only an accepted card with the box ticked approves, and only for
the exact post on that card: if the target changes before the answer, the card changes and the person is
asked again. A chat app that cannot show cards gets a refusal, never an approval.

This rests on the chat app keeping that promise. A client built to answer cards on its own could approve
without you. Use the extension in chat apps you trust, as you would with any app that can post for you.

Client IDs and secrets entered in a desktop app's extension settings reach the server as environment
variables. They never pass through the chat. A secret is moved into the OS keyring the first time the
network accepts it.

An upload is never started twice for the same approval. When the chain cannot tell whether a post went
out, it stops and asks you to check.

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

Tagged releases with a changelog are planned. Once they exist, installing a release is safer than
installing whatever is on `main` that day.

## Where it is going

The roadmap keeps open a small app with screens, served from your own computer on top of the same engine,
if people ask for it. If it is built, it will follow these rules before it ships:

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

If you find a security problem, report it privately to the author through GitHub, and do not open a public
issue for it. Once the repository is public, GitHub's private reporting will be turned on: the
**Security** tab, then **Report a vulnerability**. Never include tokens, keys or links to private videos in
a report.
