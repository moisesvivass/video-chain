# Setup guides

Do these in order, and only for what you use. To use video-chain from Claude Desktop instead of a terminal,
start with [the desktop extension](desktop-extension.md): it links back here for each network's app.

1. [ffmpeg](ffmpeg.md). Required: the chain uses it to read and prepare your videos.
2. One platform at a time: [YouTube](youtube.md), [Instagram and Facebook](meta.md), [TikTok](tiktok.md),
   [Pinterest](pinterest.md).
3. [Claude drafts](anthropic.md). Optional: without it, your own notes become the first draft.

The YouTube guide has been followed from start to finish with a real channel, and the TikTok guide and
the Instagram part of the Meta guide with test accounts. The Facebook and Pinterest guides follow each
platform's official documentation, but nobody has run them with real accounts yet. If a screen looks different from what a guide describes, trust the screen, and please
note the difference so the guide can be corrected.

Every platform guide ends the same way. You add the platform to your settings file, run
`uv run videochain connect <platform>`, and check the result with `uv run videochain doctor`. To find your
settings file, look at the `settings` line that `doctor` prints.

All platforms use the same redirect address: `http://localhost:8765/callback`. This is where the platform
sends you back after you sign in. Platforms compare it character by character, so register exactly that:
`http`, `localhost`, the port, and no slash at the end. Port 8765 must be free while `connect` runs. If it
is not, the chain tells you.
