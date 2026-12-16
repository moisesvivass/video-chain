# Claude Code

Claude Code uses the video-chain plugin. The plugin starts video-chain for you and adds a skill that teaches
Claude the steps to publish a video.

## What you need

- Claude Code 2.1.323 or later. Check with `claude --version`.
- [uv](https://docs.astral.sh/uv/getting-started/installation/). The plugin runs video-chain with it.
- A developer app for each network you post to: [YouTube](../setup/youtube.md),
  [Instagram](../setup/meta.md), [TikTok](../setup/tiktok.md).

## Install

In a Claude Code session, type:

```
/plugin install video-chain --marketplace moisesvivass/video-chain
```

Or in two steps:

```
/plugin marketplace add moisesvivass/video-chain
/plugin install video-chain@video-chain
```

From a terminal, without opening a session:

```
claude plugin install video-chain --marketplace moisesvivass/video-chain
```

The plugin works in the terminal, in the desktop app's Code tab and in the VS Code extension. They share
the same settings.

## Enter your settings

In a session, type:

```
/plugin configure video-chain@video-chain
```

Fill in the form:

| Field | What to enter |
| --- | --- |
| video-chain folder | Keep `~/video-chain`. It is the same folder the desktop extension uses, so both see the same posts. |
| Your timezone | Like `America/Toronto`. |
| Client ID and secret, per network | From the developer app of each network you use. Leave the others empty. |

Claude Code keeps the secrets in your system's secure storage, not in a settings file. They go straight to
video-chain and never into the chat.

Then type `/reload-plugins`.

## How approval works here

When the agent calls `approve`, an approval page opens in your browser on this computer. It shows the video
and the exact post for each network, with two buttons: **Post now** and
**Not now**. Post now is your approval: there is nothing else to confirm. Ask the agent how it went to get the link.

Claude Code can also show the post on a card in the chat, but a hook can accept a card with nobody there, so
cards are off. To turn them on, add the server by hand (below) with `--approval-cards` at the end.

## Running it with nobody watching (`claude -p`)

An agent can run Claude Code on its own, on a schedule or when a job comes in (`claude -p`). Nobody is at
the computer to answer a permission question, so give the run only the tools its job needs, by name, and
nothing else. With the server added by hand as `video-chain` (below), the names are `mcp__video-chain__TOOL`;
with the plugin they are `mcp__plugin_video-chain_video-chain__TOOL`.

| The job | Tools to allow |
| --- | --- |
| Look: what is planned, how each post ended | `status`, `show`, `videos` |
| Prepare a post for the person's yes | the three above, and `add`, `edit` |
| Send what the person already approved | `publish`, `tick` |

```
claude -p "..." --allowedTools "mcp__video-chain__status,mcp__video-chain__show,mcp__video-chain__videos"
```

Leave out `approve`, `resolve` and `accept`: each opens a page on this computer for a person to answer, and
in an unattended run nobody is there. Leave out `cancel` unless cancelling is the job, and `connect`, which
only the person can finish. `publish` sends only what the person approved on the page, so allowing it never
lets the run approve anything. A tool that is not allowed is refused, not asked about, so the run cannot
stop and wait.

## Check it works

Say: "set up video-chain". Claude lists what is ready and what is missing.

You can also type `/mcp`. The list shows `plugin:video-chain:video-chain` as connected.

## Where things are kept

| What | Where |
| --- | --- |
| Your settings and the list of your posts | `~/video-chain` |
| Sign-in tokens and secrets | Your system's keychain |
| video-chain's installed dependencies | `~/.claude/plugins/data/video-chain-video-chain/` |

Uninstalling the plugin removes the dependencies. It keeps `~/video-chain`.

## Without the plugin

You can add the server by hand. You then have no skill and no settings form.

```
claude mcp add --scope user --transport stdio video-chain --env VIDEOCHAIN_HOME=~/video-chain --env VIDEOCHAIN_TIMEZONE=America/Toronto -- uvx --from git+https://github.com/moisesvivass/video-chain videochain-mcp
```

Keep the name `video-chain` before the first `--env`: after it, Claude Code reads the name as one more
variable and refuses the command.

This form also needs [Git](https://git-scm.com/downloads). For each network, add its client ID and secret
the same way: `--env VIDEOCHAIN_YOUTUBE_CLIENT_ID=...` and `--env VIDEOCHAIN_YOUTUBE_CLIENT_SECRET=...`
(`META` for Instagram, `TIKTOK` for TikTok). Claude Code then keeps them in plain text in `~/.claude.json`.
After you connect the network, remove the secret: see
[Your client IDs and secrets](README.md#your-client-ids-and-secrets). The plugin avoids this.

## Troubleshooting

- **`/mcp` shows the server as failed right after install.** The first start downloads the dependencies
  and can take longer than Claude Code waits. Open `/mcp`, select the server and reconnect.
- **"uv" is not found.** Install uv, then open a new terminal so it is on your PATH.
- **The form never appeared.** Type `/plugin configure video-chain@video-chain`.
- **`setup` says a client ID is missing.** Enter it in the form, then type `/reload-plugins`.
- **The plugin does not load.** Type `/plugin` and open the Errors tab.
- **To remove it:** `/plugin uninstall video-chain@video-chain`.
