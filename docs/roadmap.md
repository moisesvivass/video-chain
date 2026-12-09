# Roadmap

## The goal: a friendly program

The chain under `src/` is the engine: the gate, intents, checkpoints and adapters. It must stay that way. The
goal is a program that a creator can use without a terminal, a settings file or knowing what OAuth is. The
command line stays as the engine's own interface, for scripts and for people who prefer it.

Every item below comes from a real run on test accounts (Dec 9 2026: the first private YouTube upload). Each
one is what a person actually struggled with, not a guess.

## Friction seen in the first real run

| What happened | What a friendly program does instead |
|---|---|
| Each new PowerShell window needed `cd` and `$env:VIDEOCHAIN_HOME` again, and commands run from a button started in the wrong folder (`program not found`). | One app to open. No folders or variables to set. |
| The client ID had to be typed into `config.toml` by hand. The first editor that opened showed an empty file. | A setup screen with one field per value, checked as it is entered. |
| The client secret went into a hidden terminal prompt. A bad paste gave a bare `HTTP 401`. | A paste field that checks the format (`GOCSPX-…`) before saving. Fixed in the engine: the error now says to use `--new-secret` (checked live against Google's token endpoint: a fake secret gives `invalid_client`, and the real secret with a made-up code gives `invalid_grant`, "connect again"). |
| `approve` waited for a typed code, and the next command ran before it was confirmed. | One screen: the exact post, and an Approve button. |
| After the upload, `publish` refused a target that was processing ("processing, not approved"). The way forward was `tick`, which nothing pointed to. | Progress shown live until the post is confirmed. Fixed in the engine: `publish` now continues a target in progress and verifies it (checked live: a second private upload went from processing to verified with a second `publish`). |
| The private video did not show on the channel page, which looked like a failure. | Show where the post is (Studio link) and that it is private. |
| Setting up the Google project took many console screens, including public home, privacy and terms pages. | A guided checklist per platform, with links that open the right screen and the values to paste. |

## Next steps (in order)

1. **Instagram without a Facebook Page.** Paused. Instagram Login needs the video at a public URL (see
   decision 0003). Options and costs to be brought to the owner before any code.
2. **TikTok and Pinterest real tests** on the `moitesting` test accounts, the same way as YouTube.
3. **A local app over the engine.** A small web page served on the person's own computer, calling the same
   services the CLI calls, so nothing in the engine is duplicated. Screens: connect accounts, add a video,
   review and approve, see progress and history.
4. **Security gaps found in the Dec 9 2026 review**, each a small branch with tests:
   - `videochain disconnect <platform>`: revoke the token at the platform and delete it from the keyring.
   - The `local` platform trusts any `<id>/post.json` in its folder as its own. Two installs pointed at one
     `export_dir` overwrite each other, and a resume after a crash could take the other's export for its own
     (found by the clone test, Dec 9 2026; the default folder is now per install). Fix: an install id in
     the sidecar; `publish` refuses a folder holding another install's post, `reconcile` reports it as not
     found. Needs a stored install id, so it waits for an approved schema change.
   - A per-run cap on how many targets one `tick` may publish, so a configuration mistake cannot flood an
     account.
   - A size check before upload against each platform's limit, and paths kept inside the chain's folders.
   - A backup of `chain.db`. It is the memory that prevents double uploads, so losing it should not be
     silent.
   - A configurable OAuth redirect port for when `8765` is taken.
   - Tagged releases with a changelog, and GitHub security advisories enabled.

