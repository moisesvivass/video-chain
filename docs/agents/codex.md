# Codex

Codex (the CLI and the IDE extension) starts video-chain as a local server. The setting lives in
`~/.codex/config.toml`, which the ChatGPT desktop app shares.

Not run by us yet. The settings below follow OpenAI's documentation.

## What you need

- Codex, signed in.
- [uv](https://docs.astral.sh/uv/getting-started/installation/) and [Git](https://git-scm.com/downloads).
- A developer app for each network you post to: [YouTube](../setup/youtube.md),
  [Instagram](../setup/meta.md), [TikTok](../setup/tiktok.md).

## Add video-chain

Run this once. It downloads video-chain, which takes about a minute:

```
uvx --from git+https://github.com/moisesvivass/video-chain videochain-mcp --help
```

Then add the server:

```
codex mcp add video-chain --env VIDEOCHAIN_HOME=~/video-chain --env VIDEOCHAIN_TIMEZONE=America/Toronto -- uvx --from git+https://github.com/moisesvivass/video-chain videochain-mcp
```

Open `~/.codex/config.toml`. Give the server more time to start, because Codex waits 10 seconds by
default, and add your client ID and secret:

```toml
[mcp_servers.video-chain]
command = "uvx"
args = ["--from", "git+https://github.com/moisesvivass/video-chain", "videochain-mcp"]
startup_timeout_sec = 120

[mcp_servers.video-chain.env]
VIDEOCHAIN_HOME = "~/video-chain"
VIDEOCHAIN_TIMEZONE = "America/Toronto"
VIDEOCHAIN_YOUTUBE_CLIENT_ID = "YOUR_YOUTUBE_CLIENT_ID"
VIDEOCHAIN_YOUTUBE_CLIENT_SECRET = "YOUR_YOUTUBE_CLIENT_SECRET"
```

Add the lines for the other networks you use: `VIDEOCHAIN_META_CLIENT_ID` and
`VIDEOCHAIN_META_CLIENT_SECRET` for Instagram, `VIDEOCHAIN_TIKTOK_CLIENT_ID` and
`VIDEOCHAIN_TIKTOK_CLIENT_SECRET` for TikTok.

The secret in this file is plain text. After you connect a network, delete its secret line and restart.
See [Your client IDs and secrets](README.md#your-client-ids-and-secrets).

## How approval works here

When the agent calls `approve`, an approval page opens in your browser on this computer. It shows the video
and the exact post for each network, with two buttons: **Approve and post** and **Not now**. Approving posts it: there is
nothing else to confirm. Ask the agent how it went to get the link.

## Check it works

```
codex mcp list
```

In a session, type `/mcp` to see the connected servers. Then say: "set up video-chain".

## Troubleshooting

- **The server times out on start.** Check `startup_timeout_sec = 120` is under `[mcp_servers.video-chain]`.
- **"uvx" is not found.** Install uv and open a new terminal.
- **In the IDE extension,** open the gear menu, select MCP servers, and restart the extension after a change.
- **No card and no page appeared.** Nothing was approved. Run `videochain approve TARGET` in a terminal.
