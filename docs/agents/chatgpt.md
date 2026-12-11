# ChatGPT desktop

The ChatGPT desktop app (macOS and Windows) can start a local server like video-chain. It keeps the
setting in `~/.codex/config.toml`, the same file Codex uses. On Windows that is
`C:\Users\YOU\.codex\config.toml`.

Not run by us yet. The settings below follow OpenAI's documentation.

## What you need

- The ChatGPT desktop app, signed in.
- [uv](https://docs.astral.sh/uv/getting-started/installation/) and [Git](https://git-scm.com/downloads).
- A developer app for each network you post to: [YouTube](../setup/youtube.md),
  [Instagram](../setup/meta.md), [TikTok](../setup/tiktok.md).

## Add video-chain

1. Open a terminal and run this once. It downloads video-chain, which takes about a minute:

   ```
   uvx --from git+https://github.com/moisesvivass/video-chain videochain-mcp --help
   ```

2. Open `~/.codex/config.toml` in a text editor. Create the file if it does not exist. Add:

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

3. Restart the ChatGPT desktop app.

You can also add it in the app: open Settings, select MCP servers, select Add server, choose STDIO, enter
the command, save, then select Restart. The file is the surer way to set the environment values.

The secrets in this file are plain text. After you connect a network, delete its secret line and restart. See
[Your client IDs and secrets](README.md#your-client-ids-and-secrets).

## How approval works here

When the agent calls `approve`, an approval page opens in your browser on this computer. It shows the video
and the exact post for each network, with two buttons: **Approve and post** and **Not now**. Approving posts it: there is
nothing else to confirm. Ask the agent how it went to get the link.

ChatGPT may also ask you to allow a tool before it runs. That is ChatGPT's own question. It does not
replace the approval of the post.

## Check it works

Say: "set up video-chain". ChatGPT lists what is ready and what is missing.

## Troubleshooting

- **The server does not start.** The default wait is 10 seconds. Keep `startup_timeout_sec = 120`, and run
  step 1 again in a terminal to see the error.
- **"uvx" is not found.** Install uv, then restart the app so it sees the new PATH.
- **The tools do not appear.** Open Settings, then MCP servers, and check video-chain is on. Restart the app.
- **No card and no page appeared.** Nothing was approved. Run `videochain approve TARGET` in a terminal.
