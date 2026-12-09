# Security

video-chain runs on your own computer, with your own developer apps. There is no server and no account
of ours in the middle. This page says what it protects, how, and where the limits are.

## Your keys and tokens

- They are stored in your operating system's keyring (Windows Credential Manager, macOS Keychain, Secret
  Service on Linux) under the service name `video-chain`.
- If no keyring is available (some Linux servers), they go to `secrets.json` in the settings folder,
  readable only by your user. `videochain doctor` tells you which one is in use. A file is weaker than a
  keyring: anyone who can read your files as you can read it.
- They are never accepted on the command line (shell history keeps those), never written to the settings
  file, the database or a log, and never included in an error message. The test suite checks this with
  sentinel values.
- The chain refuses to start if its settings file holds something that looks like a secret or token,
  and says which line, never the value. It refuses a settings folder that git would track, and `init`
  puts a `.gitignore` of `*` in that folder, which makes it safe even inside a repository. A pasted client secret is checked (not empty, no spaces, not the
  client ID) and is kept only once the platform accepts it.
- If a secret was ever shared, pasted somewhere public or committed: revoke it in the platform's developer
  console and make a new one. Deleting it from a file or from git history is not enough.
- Each OAuth connection uses a local redirect (`http://localhost:8765/callback`) that accepts one request,
  checks the `state` value, and closes. PKCE is used wherever the platform supports it.

## What gets published

- Nothing is published without a person's approval of that exact version: the approval is bound to a
  digest of the file, the text, the account, the visibility and the time. Any change voids it.
- `approve` needs an interactive terminal and a code typed by hand. This stops scripts and coding agents
  from approving by accident or by being told to. It is a strong speed bump, not a lock: a program that
  controls your terminal could still type the code. Keep it in mind if you let an agent run commands on
  your machine unattended.
- An upload is never started twice for the same approval. When the chain cannot tell whether a post went
  out, it stops and asks you.

## Costs

- The Claude writer is optional. It sends one request per video with at most four small frames, caps the
  answer size, and stops after a daily number of drafts (`DAILY_CAP` in `services/draft.py`). Give its key
  its own Anthropic workspace with a monthly spend limit.
- Platform APIs used here are free, with daily quotas the chain respects (it pauses until the reset).

## If many people install it

Each person uses their own developer apps, keys and quotas, on their own computer (decision 0005). So one
person's leak or abuse affects only their own app, and there is no central store of everyone's tokens to
attack. What grows with the number of installs is the cost of a compromised release, so:

- `main` changes only through pull requests that pass CI and a review. CI scans the whole history for
  credentials (gitleaks), audits the locked dependencies for known vulnerabilities (pip-audit), and runs
  the tests on Windows, macOS and Linux.
- Dependencies are locked with hashes (`uv.lock`), CI actions are pinned to a commit, and Dependabot
  proposes updates as pull requests.
- Install a tagged release rather than the tip of `main`.
- The chain never updates itself and never sends usage data.

## Where it is going

The roadmap's local app will be held to these rules before it ships:

- It listens on `127.0.0.1` only. It checks the `Host` header, against DNS rebinding. It requires a
  session token made when the app starts, and a CSRF check on every action that changes something,
  above all on approving. No wildcard CORS.
- A secret is pasted into a field that sends it straight to the keyring. It is never kept in the
  browser, never sent back to the page and never logged.
- AI output only ever proposes text. It never triggers an action, and text it reads from others is data,
  never instructions.

If a hosted version is ever considered, that is a new decision with its own review: per-user data
isolation, tokens encrypted at rest, per-user and per-IP limits, and a data deletion policy.

## Reporting a problem

Report a vulnerability privately through GitHub: the repository's **Security** tab, then **Report a
vulnerability**. Do not open a public issue for it. Never include tokens, keys or private video links in a
report. Fixes are released as a new tagged version with a security advisory.
