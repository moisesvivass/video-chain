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

## Reporting a problem

Open a GitHub issue without any secret in it, or write to the author through the GitHub profile in the
README. Please do not include tokens, keys, or private video links.
