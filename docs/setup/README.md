# Setup guides

Pick the way you use video-chain, then do the guides in order, and only for what you use.

| You use | Start with |
|---|---|
| Claude Desktop, no terminal | [The desktop extension](desktop-extension.md). It sends you to the guides below at the right moment. |
| Another chat app or agent | [The agent guides](../agents/README.md), then the guides below. |
| The command line | The guides below, in order. |

1. [ffmpeg](ffmpeg.md). Required: video-chain uses it to read and prepare your videos. It is the one step
   that needs a terminal.
2. One network at a time: [YouTube](youtube.md) (about 20 minutes), [Instagram and Facebook](meta.md)
   (about 30 minutes), [TikTok](tiktok.md) (about 30 minutes), [Pinterest](pinterest.md) (command line
   only). Each guide may take longer the first time. Start with YouTube.
3. [Claude drafts](anthropic.md). Optional and command line only: without it, your own notes become the
   first draft, or your agent writes the text.

If something does not work, see [troubleshooting](../troubleshooting.md).

## What has been tested

The YouTube guide has been followed from start to finish with a real channel, and the TikTok guide and
the Instagram part of the Meta guide with test accounts, all from the command line. The desktop extension
guide has not been followed from start to finish in Claude Desktop with a real account yet. The Facebook
and Pinterest guides follow each platform's official documentation, but nobody has run them with real
accounts yet. If a screen looks different from what a guide describes, trust the screen, and please
[tell us](https://github.com/moisesvivass/video-chain/issues) so the guide can be corrected.

## How each guide ends

Each network guide first takes you through the network's developer console, until you hold two values: an
ID and a secret.

- **With the desktop extension**, you stop at the box that says "Using the desktop extension? Stop here",
  paste the two values into the extension's settings, and ask in the chat to connect.
- **On the command line**, you add the platform to your settings file, run
  `uv run videochain connect <platform>`, and check the result with `uv run videochain doctor`. To find your
  settings file, look at the `settings` line that `doctor` prints.

The two values have different names on each network. They are the same two things:

| Network | The ID is called | The secret is called |
|---|---|---|
| YouTube (Google) | Client ID | Client secret |
| Instagram and Facebook (Meta) | App ID | App secret |
| TikTok | Client key | Client secret |
| Pinterest | App ID | App secret key |

In the settings file the ID always goes in `client_id`, whatever the network calls it.

## The sign-in address

When you connect, the network sends your browser back to video-chain at `http://localhost:8765/callback`.
That address is on your own computer. Port 8765 must be free while you connect. If it is not, video-chain
tells you.

What you register in each developer console differs:

| Network | What you enter in its console |
|---|---|
| YouTube | Nothing. A Desktop app client needs no redirect address. |
| Instagram and Facebook | A **Website** platform with the Site URL `http://localhost:8765/`. No redirect address. |
| TikTok | The redirect address `http://localhost:8765/callback`, on the **Desktop** tab of Login Kit. |
| Pinterest | The redirect address `http://localhost:8765/callback`. |

Where a console takes the redirect address, it compares it character by character, so enter exactly that:
`http`, `localhost`, the port, and no slash at the end.
