# Cursor

Cursor starts video-chain as a local server from `~/.cursor/mcp.json`. On Windows that is
`C:\Users\YOU\.cursor\mcp.json`.

Cursor's documentation now lives under Grok Build (docs.grok.com/build). The file and its format are the
same, and the Grok Build terminal app reads it too.

Not run by us yet. The settings below follow that documentation.

## What you need

- Cursor, signed in.
- [uv](https://docs.astral.sh/uv/getting-started/installation/) and [Git](https://git-scm.com/downloads).
- A developer app for each network you post to: [YouTube](../setup/youtube.md),
  [Instagram](../setup/meta.md), [TikTok](../setup/tiktok.md).

## Add video-chain

1. Open a terminal and run this once. It downloads video-chain, which takes about a minute:

   ```
   uvx --from git+https://github.com/moisesvivass/video-chain videochain-mcp --help
   ```

2. Open `~/.cursor/mcp.json`. Create it if it does not exist. Add:

   ```json
   {
     "mcpServers": {
       "video-chain": {
         "type": "stdio",
         "command": "uvx",
         "args": ["--from", "git+https://github.com/moisesvivass/video-chain", "videochain-mcp"],
         "env": {
           "VIDEOCHAIN_HOME": "${userHome}/video-chain",
           "VIDEOCHAIN_TIMEZONE": "America/Toronto",
           "VIDEOCHAIN_YOUTUBE_CLIENT_ID": "YOUR_YOUTUBE_CLIENT_ID",
           "VIDEOCHAIN_YOUTUBE_CLIENT_SECRET": "YOUR_YOUTUBE_CLIENT_SECRET"
         }
       }
     }
   }
   ```

   Add the lines for the other networks you use: `VIDEOCHAIN_META_CLIENT_ID` and
   `VIDEOCHAIN_META_CLIENT_SECRET` for Instagram, `VIDEOCHAIN_TIKTOK_CLIENT_ID` and
   `VIDEOCHAIN_TIKTOK_CLIENT_SECRET` for TikTok.

3. Open Customize in the sidebar and check video-chain is on. Restart the app if it is not listed.

Put this in the file in your home folder, not in a project's `.cursor/mcp.json`. A project file can end up
in git, with your secrets in it.

The secrets in this file are plain text. After you connect a network, delete its secret line and restart. See
[Your client IDs and secrets](README.md#your-client-ids-and-secrets).

## How approval works here

When the agent calls `approve`, an approval page opens in your browser on this computer. It shows the video
and the exact post for each network, with two buttons: **Approve and post** and **Not now**. Approving posts it: there is
nothing else to confirm. Ask the agent how it went to get the link.

The app also asks before it uses a tool, depending on your run mode. Do not use "Run Everything" with
video-chain.

## Check it works

Say: "set up video-chain". The agent lists what is ready and what is missing.

## Troubleshooting

- **video-chain is not in the list.** Check the file is valid JSON and is in your home folder. Restart the
  app.
- **The server fails to start.** Run step 1 again in a terminal to see the error.
- **"uvx" is not found.** Install uv, then restart the app so it sees the new PATH.
- **No card and no page appeared.** Nothing was approved. Run `videochain approve TARGET` in a terminal.
