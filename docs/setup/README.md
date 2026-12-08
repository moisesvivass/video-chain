# Setup guides

Do them in this order, and only for what you use:

1. [ffmpeg](ffmpeg.md): required.
2. One platform at a time: [YouTube](youtube.md), [Instagram and Facebook](meta.md), [TikTok](tiktok.md),
   [Pinterest](pinterest.md).
3. [Claude drafts](anthropic.md): optional.

Every platform guide ends the same way: add the platform to your settings file, run
`uv run videochain connect <platform>`, and check with `uv run videochain doctor`.

Where to find your settings file: `uv run videochain doctor` prints its path on the `settings` line.

The redirect address the chain uses for every platform is on port 8765, path `/callback`. Each guide says
the exact address to register.
