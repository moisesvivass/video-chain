# Privacy

video-chain runs on your own computer. It has no server of its own, no account with us, and no telemetry: it
never reports usage, errors or anything else to the author or to anyone but the services listed below.

## What it stores, and where

Everything is on your computer, in two places.

**1. The video-chain folder.** In the desktop extension this is the folder you chose in its settings
(by default `video-chain` in your home folder). On the command line it is the folder `videochain doctor`
shows, or the one you pass with `--home`.

| File | What it holds |
|---|---|
| `config.toml` | Your settings: timezone, which networks are on, an account label and the client ID of each developer app. No secrets. |
| `chain.db` | A SQLite database with the list of your posts: each video's file path, its fingerprint (SHA-256), length and size, your notes, every draft of the title, text and tags, your approvals, the state of each post, the link to the published post, and a history of what happened. Your videos themselves are not copied into it. |
| `work/` | Working files made from your videos: a muted copy when you ask for one, four small still frames per video when Claude writes the drafts, and any old post you download with `videochain fetch`. |
| `exports/` | What the `local` network writes: a copy of the video and its text, for testing. |
| `secret-names.json` | The names of the secrets kept in the keyring (a keyring cannot list them). Names only, never values. |
| `agent-keys.json` | Only if you use HTTP mode: each agent's name, when its key was made, and a SHA-256 fingerprint of the key. Never the key itself. |
| `agent-audit.log` | Only if you use HTTP mode: one line per request (time, agent name, path, result). No keys, no post text, no content. |
| `run.lock`, `refresh.lock`, `.gitignore` | Housekeeping. The `.gitignore` keeps the folder out of git. |

**2. Your operating system's keyring** (Windows Credential Manager, macOS Keychain, or the Secret Service on
Linux), under the service name `video-chain`. This is the only place tokens and secrets are kept.

| Entry name | What it is |
|---|---|
| `youtube:<account>:token`, `instagram:<account>:token`, `facebook:<account>:token`, `tiktok:<account>:token`, `pinterest:<account>:token` | The sign-in tokens of each account you connected. `<account>` is the label in `config.toml`; in the desktop extension it is the network's name. |
| `youtube:app:client_secret`, `meta:app:client_secret`, `tiktok:app:client_secret`, `pinterest:app:client_secret` | The client secret of each developer app you created. |
| `claude:default:api_key` | Your Anthropic API key, only if you stored one. |

If the computer has no keyring (some Linux servers), the same entries go to `secrets.json` in the video-chain
folder, readable only by your user. `videochain doctor` warns when that is the case.

In the desktop extension you type your apps' keys into its settings form. Claude Desktop keeps that form and
hands the values to video-chain when it starts. They do not pass through the chat.

## What it sends, and to whom

video-chain talks only to the official APIs of the networks you connect, with your own developer app and your
own sign-in:

| When you use | It contacts | It sends |
|---|---|---|
| YouTube | Google (`accounts.google.com`, `oauth2.googleapis.com`, `www.googleapis.com`, `youtube.googleapis.com`) | Your sign-in, the video, its title, description, tags and settings. |
| Instagram, Facebook | Meta (`www.facebook.com`, `graph.facebook.com`, `rupload.facebook.com`) | Your sign-in, the video, its caption and settings. |
| TikTok | TikTok (`www.tiktok.com`, `open.tiktokapis.com`) | Your sign-in, the video, its caption and settings. |
| Pinterest | Pinterest (`www.pinterest.com`, `api.pinterest.com`) | Your sign-in, the video, its title and text. |
| Claude drafts (off unless you turn them on) | Anthropic (`api.anthropic.com`) | Your notes for the video, its length and shape, and four still frames 512 px wide. Not the video, and not its file name. |

A network you have not connected is never contacted. A video is sent only after you approve that exact post.
video-chain also reads from a network you connected: your account's name, the state of a post it published,
and the list of your own posts when you run `videochain catalog`.
Each service handles what it receives under its own policy:
[Google](https://policies.google.com/privacy), [Meta](https://www.facebook.com/privacy/policy/),
[TikTok](https://www.tiktok.com/legal/privacy-policy), [Pinterest](https://policy.pinterest.com/privacy-policy),
[Anthropic](https://www.anthropic.com/legal/privacy).

Two things are outside video-chain's control:

- **The chat app.** When you use video-chain from a chat app, the AI sees what the tools answer: your notes,
  drafts, file paths and the state of your posts. The chat app's own privacy policy covers that. The AI never
  sees your tokens or secrets.
- **The first start of the desktop extension.** Claude Desktop downloads Python and the libraries video-chain
  needs from their public sources. That download carries none of your data.

### Agents you connect

The agent you use (Claude, Muse, Grok or another) sees what video-chain's tools return: your posts' titles,
texts, states and links, and the names of the videos in your videos folder. It never sees your keys,
secrets or tokens, and it never sees the approval page. That agent's own privacy policy covers what it does
with what it sees; some agents use conversations for training unless you opt out.

The approval page is served only on this computer (`127.0.0.1`). In HTTP mode, video-chain is reachable
from the internet only through a tunnel you open yourself, and only with an agent key you made.

## How to delete everything

1. **Remove the extension**, if you installed it: in Claude Desktop, open Settings, then Extensions, and remove
   video-chain. That is also where the keys you typed in its form are kept.
2. **Delete the keyring entries.** Open `secret-names.json` in the video-chain folder first: it lists the
   entries to look for.
   - Windows: open **Credential Manager**, then **Windows Credentials**. Remove every entry whose name is
     `video-chain` or ends in `@video-chain`.
   - Mac: open **Keychain Access**, search for `video-chain`, and delete every result.
   - Linux: open **Passwords and Keys**, search for `video-chain`, and delete every result.
3. **Delete the video-chain folder.** This removes your settings, the list of your posts and the working files.
   Your original videos are somewhere else and stay where they are.
4. **Remove video-chain's access at each network**, so the old sign-ins stop working there too:
   - Google: https://myaccount.google.com/connections
   - Facebook and Instagram: in Facebook, Settings, then **Business integrations**.
   - TikTok: in the app, Settings and privacy, then Security and permissions, then **Manage app permissions**.
   - Pinterest: Settings, then **Security**, then the list of connected apps.
5. Optional: delete the developer apps you created at Google, Meta and TikTok, and the API key in the Anthropic
   Console.

Posts you already published stay on each network until you delete them there.

## Questions

Open an issue at https://github.com/moisesvivass/video-chain/issues. Do not put tokens, keys or links to
private videos in it. For a security problem, see [SECURITY.md](SECURITY.md).
