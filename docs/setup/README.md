# Setup guides

Do them in this order, and only for what you use:

1. [ffmpeg](ffmpeg.md): required.
2. One platform at a time: [YouTube](youtube.md), [Instagram and Facebook](meta.md), [TikTok](tiktok.md),
   [Pinterest](pinterest.md).
3. [Claude drafts](anthropic.md): optional.

Every platform guide ends the same way: add the platform to your settings file, run
`uv run videochain connect <platform>`, and check with `uv run videochain doctor`.

Where to find your settings file: `uv run videochain doctor` prints its path on the `settings` line.

The redirect address is the same for every platform: `http://localhost:8765/callback`. Platforms compare it
character by character, so register exactly that: `http`, `localhost`, the port, no slash at the end. During
`connect`, port 8765 must be free; the chain says so if it is not.
