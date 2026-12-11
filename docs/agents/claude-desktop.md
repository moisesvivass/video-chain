# Claude Desktop

Claude Desktop uses the desktop extension, one file called `video-chain.mcpb`. It needs no terminal.

The full guide is [Use video-chain from your desktop chat app](../setup/desktop-extension.md). The short
version:

1. Download
   [video-chain.mcpb](https://github.com/moisesvivass/video-chain/releases/latest/download/video-chain.mcpb).
2. Open it with a double click, or drag it onto Claude Desktop. Confirm the install.
3. Fill in the extension's settings: your timezone, and the client ID and secret of each network you use.
4. Start a new chat and say: "set up video-chain".

## How approval works here

When the agent calls `approve`, an approval page opens in your browser on this computer. It shows the video
and the exact post for each network, with two buttons: **Approve and post** and **Not now**. Approving posts it: there is
nothing else to confirm. Ask the agent how it went to get the link.

## Check it works

Say: "set up video-chain". You get a list of what is ready and what is missing.

## Troubleshooting

- **The file does not open with a double click.** Update Claude Desktop, then drag the file onto the
  Extensions page in Settings.
- **The first start is slow.** It downloads what it needs once. Keep the internet on and wait a few minutes.
- **There is no Extensions page in Settings.** Your organization turned extensions off.
- **Nothing happens after "approve".** Look for a new tab in your browser. That is the approval page.
