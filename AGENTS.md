# Instructions for coding agents

This file is for Claude Code, Codex, Gemini CLI and any other agent working in this repository, whether
you are helping a person use video-chain or changing its code.

## Helping a person use it

- Walk them through `README.md`, then the setup guide in `docs/setup/` for each platform they use. Go one
  step at a time and check each step with `uv run videochain doctor` (`--json` is easier for you to read).
- If the chain's MCP server is connected (`videochain-mcp`), use its tools; they say when the person has
  to step in. Ask the person before `publish`: it posts on their real account.
- **Never approve for them.** `videochain approve` needs a person at an interactive terminal typing a
  code. Do not try to get around it (no piping, no pseudo-terminals, no editing the database). Show them
  `videochain show TARGET`, and tell them to run `videochain approve TARGET` themselves.
- **Never ask for, read, print or store secrets.** API keys and tokens are entered by the person into
  `videochain connect`, which keeps them in the OS keyring. Do not put them in files, commands, chat or
  commit messages. If a person pastes a secret into the chat, tell them to revoke it and make a new one.
- **Uncertain means ask.** A target in `uncertain` may already be live. Tell the person to look on the
  platform, then run `videochain resolve TARGET --found ID` or `--not-posted`. Never decide for them.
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
