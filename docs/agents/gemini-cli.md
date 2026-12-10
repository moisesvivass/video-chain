# Gemini CLI

Gemini CLI starts video-chain as a local server. Google replaced Gemini CLI with Antigravity CLI for free
and Google One accounts on June 18, 2026. Both are covered here.

The Gemini app (web and phone) cannot start a local server, and it only accepts connectors that sign in
with OAuth, which video-chain does not offer yet. Use Gemini CLI or Antigravity CLI instead.

Not run by us yet. The settings below follow Google's documentation.

## What you need

- Gemini CLI or Antigravity CLI, signed in.
- [uv](https://docs.astral.sh/uv/getting-started/installation/) and [Git](https://git-scm.com/downloads).
- [ffmpeg](../setup/ffmpeg.md).
- A developer app for each network you post to: [YouTube](../setup/youtube.md),
  [Instagram](../setup/meta.md), [TikTok](../setup/tiktok.md).

Run this once. It downloads video-chain, which takes about a minute:

```
uvx --from git+https://github.com/moisesvivass/video-chain videochain-mcp --help
```

## Gemini CLI

Open `~/.gemini/settings.json`. Create it if it does not exist. Add:

```json
{
  "mcpServers": {
    "video-chain": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/moisesvivass/video-chain", "videochain-mcp"],
      "env": {
        "VIDEOCHAIN_HOME": "~/video-chain",
        "VIDEOCHAIN_TIMEZONE": "America/Toronto",
        "VIDEOCHAIN_YOUTUBE_CLIENT_ID": "YOUR_YOUTUBE_CLIENT_ID",
        "VIDEOCHAIN_YOUTUBE_CLIENT_SECRET": "YOUR_YOUTUBE_CLIENT_SECRET"
      }
    }
  }
}
```

If the file already has other settings, add only the `"video-chain"` part inside `"mcpServers"`.

Add the lines for the other networks you use: `VIDEOCHAIN_META_CLIENT_ID` and
`VIDEOCHAIN_META_CLIENT_SECRET` for Instagram, `VIDEOCHAIN_TIKTOK_CLIENT_ID` and
`VIDEOCHAIN_TIKTOK_CLIENT_SECRET` for TikTok.

The secret in this file is plain text. After you connect a network, delete its secret line and restart.
See [Your client IDs and secrets](README.md#your-client-ids-and-secrets).

Or use the command, then add your client ID and secret to the file:

```
gemini mcp add --scope user -e VIDEOCHAIN_HOME=~/video-chain -e VIDEOCHAIN_TIMEZONE=America/Toronto video-chain uvx -- --from git+https://github.com/moisesvivass/video-chain videochain-mcp
```

Write the values in `env`, as above. Gemini CLI hides values whose names contain SECRET, TOKEN or KEY from
the servers it starts, unless they are written there. A secret set only in your terminal does not reach
video-chain.

## Antigravity CLI

Open `~/.gemini/config/mcp_config.json` and add the same `"video-chain"` block as above. Or use the
command:

```
agy mcp add -e VIDEOCHAIN_HOME=~/video-chain -e VIDEOCHAIN_TIMEZONE=America/Toronto video-chain uvx -- --from git+https://github.com/moisesvivass/video-chain videochain-mcp
```

Check the result with `/mcp`, which opens its server manager.

## How approval works here

Gemini CLI does not show approval cards. When the agent calls `approve`, an approval page opens in your
browser on this computer. Press Approve or Not now. We have not confirmed what Antigravity CLI does. Expect
the approval page.

Gemini CLI also asks you to confirm each tool before it runs. Do not set `"trust": true` for video-chain:
keep that question on.

## Check it works

```
gemini mcp list
```

In a session, type `/mcp`. Then say: "set up video-chain".

## Troubleshooting

- **The server is listed as disconnected.** Run the `uvx ... --help` line above in a terminal to see the
  error.
- **"uvx" is not found.** Install uv and open a new terminal.
- **`setup` says a client ID is missing.** Check its line in `env`, then restart the CLI.
- **No page appeared.** Nothing was approved. Run `videochain approve TARGET` in a terminal.
