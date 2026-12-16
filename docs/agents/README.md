# Connect your agent

video-chain works with any agent that speaks MCP. Pick yours. Each guide has what you need, the exact
settings to paste, how to check it works, and what to do when it does not.

| Agent | How it connects | Approval works as | Status |
| --- | --- | --- | --- |
| [Claude Desktop](claude-desktop.md) | Desktop extension (`video-chain.mcpb`) | Approval page in your browser | Tested on Windows on Dec 10 2026 with the `local` network, from installing to published. Not run with a real account yet. |
| [Claude Code](claude-code.md) | Plugin, one install line | Approval page in your browser | Plugin install and server start tested. |
| [ChatGPT desktop](chatgpt.md) | Local server in `~/.codex/config.toml` | Approval page in your browser | Settings checked against OpenAI's docs. Not run by us yet. |
| [Codex](codex.md) | `codex mcp add`, same file as ChatGPT desktop | Approval page in your browser | Settings checked against OpenAI's docs. Not run by us yet. |
| [Gemini CLI](gemini-cli.md) | `gemini mcp add`, or `agy mcp add` in Antigravity CLI | Approval page in your browser | Settings checked against Google's docs. Not run by us yet. |
| [Cursor](cursor.md) | `~/.cursor/mcp.json` | Approval page in your browser | Settings checked against its docs. Not run by us yet. |
| [Cloud agents](remote-agents.md) (Claude Duet, Meta Muse, Grok and others) | HTTP mode with an agent key | Approval page on your computer | See [HTTP mode](http-mode.md). |

To approve from your phone when an agent works on its own, see [Approve from your phone](phone.md).

## What is the same everywhere

- **video-chain runs on your computer.** Your sign-ins and keys stay there.
- **You approve, on a page in your browser.** The agent calls `approve`, and the page opens on this computer
  with the video, the exact post for each network and two buttons. The terminal command `videochain approve TARGET` also
  works. What each way rests on is in [SECURITY.md](../../SECURITY.md).
- **One settings folder.** Every guide uses `~/video-chain`, so all your agents see the same posts.
- **First thing to say:** "set up video-chain". The agent lists what is ready and what is missing.

## What you need for every agent except Claude Desktop

- [uv](https://docs.astral.sh/uv/getting-started/installation/), which downloads and runs video-chain.
- [Git](https://git-scm.com/downloads), which uv uses to fetch it from GitHub. Claude Code's plugin does
  not need this.
- A developer app for each network you post to: [YouTube](../setup/youtube.md),
  [Instagram](../setup/meta.md), [TikTok](../setup/tiktok.md).

## Your client IDs and secrets

Each network gives you a client ID and a client secret. Claude Desktop and Claude Code ask for them in a
form and keep the secrets in your system's secure storage.

The other agents read them from a settings file, in plain text. So do this:

1. Put the client ID and the secret in the file, as the guide shows.
2. Say "connect my YouTube" (or Instagram, or TikTok) and sign in.
3. The first time a secret works, video-chain moves it into your system's keychain. Then delete the
   secret's line from the file and restart the agent.

Never paste a secret into the chat.
