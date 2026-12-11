# Review rules

Rules `/code-review` applies to every change in this repo. Each one is a hard rule from the
owner's global setup: flag any violation as a finding, with the file and line.

## TypeScript / React
- No `any` (explicit or via `as any`). Use a real type, `unknown` plus narrowing, or a generic.
- No API calls inside components. Network access lives in `services/`; components call a hook or service.
- Types live in `types/`, logic in `hooks/`, API in `services/`, UI in `components/`.
- Naming: components `PascalCase.tsx`, hooks `useHook.ts`, services `camelCase.ts`.
- Frontend env vars use the `VITE_` prefix and never hold a secret key. Secret keys stay behind a backend proxy.

## Python / FastAPI / SQL
- No f-string, `%` or `+` built SQL with user input. Use bound parameters (`text(...)` with `:name`, ORM filters).
  Placeholder lists generated from a count (e.g. `:geo_0, :geo_1`) are fine when the values are still bound.
  The one other exception: column names in `store/targets.py`, generated from its enforced `_COLUMNS` allow-list.
- Every query on user-owned data filters by `user_id`. Ownership is checked in the backend, never trusted from the client.
- CORS lists exact origins. Flag `allow_origins=["*"]` or any wildcard.
- Endpoints that call a paid API (Claude, etc.) have a per-IP rate limit, a global daily cap, and a capped `max_tokens`.

## Secrets and files
- No secrets in code: API keys, tokens, passwords, DB URLs with credentials. They come from env vars.
- Never commit `.env`, `.csv`, `.db`, `token.json`, `client_secret*`, or `CLAUDE.md`.
- Error responses don't leak stack traces, SQL, or secret values to the client.

## video-chain (this repo)
The numbered rules in `docs/architecture.md` ("The rules the code enforces") are hard rules here. Flag:
- Any call to `Platform.publish` outside `services/publish.py`, or an adapter's irreversible call (create,
  upload finish, publish) made before its checkpoint or intent is saved.
- A retry, or `idempotent=True`, on a call that creates something on a platform. Mutations run once; a
  timeout on one is `uncertain`, never retried.
- A path that turns `uncertain` into a retry, or that releases an intent without proof or a person. Once a
  checkpoint holds a remote handle (session, publish id, container), a failure to continue is `uncertain`,
  never `invalid`, unless the platform's status proves nothing was posted.
- A live post turned into a failure by a cosmetic step (link, thumbnail, read-back).
- Anything that could put a token, client secret or signed URL into a URL query, a log line, an error
  reason, the database or printed output. Tokens go in headers. One documented exception: TikTok's
  short-lived pre-signed `upload_url` is kept in the checkpoint, because a resume without it would post twice.
- A way to approve without a person (decision 0006). The command line needs the code typed at an
  interactive terminal. The MCP `approve` tool may take its answer only from the approval page, or from a
  card (form elicitation) when the person started the server with `--approval-cards`. Flag any approval that
  comes from a tool argument, an env var or a default, and any card offered to a client over HTTP.
- An approval page reachable from anywhere but `127.0.0.1`, or one whose Approve action another website,
  a script or the model could trigger: it must accept only a request that comes from its own page.
- An import that breaks the layer table in `tests/test_architecture.py`.
- A new platform fact in code without a source in `docs/platforms/`, or a fact proven in a real run that is
  not recorded there.
- A new place that reads or writes a secret without the guardrails: shape check, kept only after the
  platform accepts it, never echoed back.
- A new outgoing network call that is not a platform call the person asked for (telemetry, update checks,
  analytics), or a shared app, embedded client ID or secret (decision 0005).
- A new dependency without a reason, or a CI action not pinned to a commit.
- A new OAuth scope without a written reason in `docs/platforms/`.
- File paths taken from input that can reach outside the folders the chain owns; uploads without a size
  check before sending.
- Behaviour changed without a test, or a fix for something seen in a real run without a test reproducing it.

## Out of scope
Don't flag style that a formatter or linter already handles.
