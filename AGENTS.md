# Instructions for coding agents

This file is for Claude Code, Codex, Gemini CLI and any other agent working in this repository, whether
you are helping a person use video-chain or changing its code.

## Helping a person use it

- Walk them through `README.md`, then the setup guide in `docs/setup/` for each platform they use. Go one
  step at a time. Check each step with the `setup` tool, or with `uv run videochain doctor` (`--json` is
  easier for you to read). When something fails, look in `docs/troubleshooting.md`.
- If the chain's MCP server is connected (`videochain-mcp`), use its tools; they say when the person has
  to step in. Ask the person before `publish`: it posts on their real account.
- The guide for each agent app is in `docs/agents/`.
- **Never approve for them.** Call the `approve` tool: it shows the person the exact post in an approval
  card in the chat, or on an approval page in their browser, and only the person can answer. Never answer
  the card, click the page or open its address yourself. From a terminal, `videochain approve TARGET` needs
  a person typing a code. Do not try to get around any of these (no piping, no pseudo-terminals, no browser
  automation, no editing the database). A "Not approved" answer is final until the person asks again.
- **Never ask for, read, print or store secrets.** The person types API keys and client secrets into the
  desktop extension's settings form or into `videochain connect`, which keeps them in the OS keyring. The
  `connect` tool only opens the sign-in page in their browser. Do not put secrets in files, commands, chat
  or commit messages. If a person pastes a secret into the chat, tell them to revoke it and make a new one.
- **Uncertain means ask.** A target in `uncertain` may already be live. Run `tick` first; if it is still
  uncertain, the `resolve` tool asks the person on a page in their browser. Never decide for them.
- Do not edit `chain.db`. Every change goes through a command, so the history stays true.

## Changing the code

Read `docs/architecture.md` first. The essentials:

- Layers, each importing only from the ones above it: `domain` → `store` / `media` / `auth` →
  `platforms` / `recipe` → `services` → `frontend` → `cli` and `mcp` (side by side). `config` is read only by
  the front ends. `tests/test_architecture.py`
  enforces this.
- `services/publish.py` is the only code that calls `Platform.publish`. Uploads start only after the gate
  (`domain/gate.py`) allows them, and only with an upload intent recorded first.
- An adapter must call `save(checkpoint)` right after every call that creates something on the platform.
  See the `Platform.publish` docstring in `domain/ports.py`.
- Errors from platforms are one of five kinds (`domain/errors.py`). When in doubt whether something was
  posted, the kind is `uncertain`, never a retry.
- Secrets never appear in an exception message, a log line, the database or test output. Tests check
  this with sentinel values; keep those tests passing.
- Platform facts come from `docs/platforms/`. If you learn something new about an API, update that sheet
  in the same change, with the source.

Before you say a change is done:

```
uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy && uv run pytest
```

Conventions: Python 3.12+, type hints everywhere (mypy strict), small modules, conventional commit
messages (`feat:`, `fix:`, `refactor:`, `docs:`, `test:`, `chore:`), one topic per branch.
