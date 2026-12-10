# Use video-chain from your desktop chat app

This is the easiest way to use video-chain. You install it in your desktop chat app, then ask in the chat:
"publish this video on YouTube, Instagram and TikTok". It needs no terminal.

It runs on your own computer, so your sign-ins and keys stay there. Nothing goes out until you approve the
exact post in an approval card, and each post goes out once.

Tested so far: the bundle builds, starts the way a desktop app starts it, and its approval card works in
Claude Code. The steps below have not been run in Claude Desktop with a real account yet.

## What you need

- **Claude Desktop** on Windows or a Mac. The extension is an MCPB bundle (a `.mcpb` file). Other desktop
  apps that read MCPB bundles take the same file.
- **ffmpeg**, which reads your videos. On Windows: `winget install Gyan.FFmpeg`. On a Mac:
  `brew install ffmpeg`. The `setup` tool tells you if it is missing.
- **A developer app for each network** you post to. Each one takes about 20 minutes, once:
  [YouTube](youtube.md), [Instagram](meta.md), [TikTok](tiktok.md). Follow each guide until it gives you a
  client ID and a client secret. Then skip its last step, because you connect from the chat instead.

## Install

1. Get `video-chain.mcpb` from the releases page, or build it yourself (see below).
2. Open it with a double click, or drag it onto Claude Desktop. Claude asks you to confirm.
3. In the extension's settings (Settings, then Extensions, then video-chain), fill in:
   - **video-chain folder**: where it keeps your settings and the list of your posts. Keep the default
     unless you have a reason. It must not be inside a git repository.
   - **Your timezone**, like `America/Toronto`.
   - **The client ID and secret** of each network you use. Claude keeps the secrets in your system's
     keychain. They go to video-chain directly and never into the chat, so the AI never sees them.
4. Start a new chat and ask: "set up video-chain". The `setup` tool lists what is ready and what is missing.

## Connect your accounts

In the chat, ask: "connect my YouTube" (or Instagram, or TikTok). A browser tab opens on the network's
sign-in page. Sign in, accept, and the tab says you can close it. The chat then says the account is
connected, and video-chain turns that network on in your settings.

The first time a secret works, video-chain moves it into your system's keychain, so you could clear the
field afterwards.

## Publish

Ask in the chat, for example:

> Publish `C:\Videos\bread.mp4` on YouTube and TikTok. It's a 30-second recipe for no-knead bread.

The AI adds the video, writes a title and caption for each network, and shows you what it wrote. Ask for any
change. When it is ready, it calls `approve`: Claude shows you a card with exactly what will go out, with the
file, account, visibility, title and text. Only you can answer it. Tick the box and accept, and the AI then
publishes. If anything changes after you approve, the approval is cancelled and you get a new card.

## When the card does not appear

Some chat apps cannot show approval cards. Then `approve` refuses, and nothing is approved. You can approve
in a terminal instead, with `videochain approve TARGET`. The [main README](../../README.md) shows how.

## Build the bundle yourself

From a copy of this repository, with [uv](https://docs.astral.sh/uv/) and Node.js installed:

```
uv run python scripts/build_extension.py
```

It writes `dist/video-chain.mcpb`. The bundle holds the source and the dependency list (`uv.lock`), not the
dependencies themselves: the desktop app installs them with uv the first time it starts the extension.
