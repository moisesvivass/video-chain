# Let Claude write the first drafts

Optional. Without it, your notes become the draft on every platform and you edit from there.

1. Create an Anthropic Console account at https://console.anthropic.com.
2. Create a workspace just for video-chain and set a monthly spend limit on it (a dollar or two is plenty:
   each draft is one small request to Claude Haiku).
3. Create an API key in that workspace.
4. Store it, then turn the writer on:
   ```
   uv run videochain connect claude
   ```
   Paste the key when asked (it is not shown). Then in your settings file set `writer = "claude"`.
5. `uv run videochain doctor` should show `ok writer Claude key stored`.

What is sent: your notes, the video's length and shape, and four still frames 512 px wide. Nothing else.
What comes back: one draft per platform, which you review and can edit before approving.

Limits in code: `max_tokens` capped at 2000, four frames, notes cut at 2000 characters, and 10 calls a
day (`DAILY_CAP`), each drafting every platform of one video. A call counts even when it fails, since it
may have been paid for. When Claude declines or the answer is cut short, you get a clear error and can
write the draft yourself with `videochain edit`.
