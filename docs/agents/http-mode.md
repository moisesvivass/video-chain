# Connect an agent in the cloud (Claude Duet, Meta Muse, Grok and others)

Some agents run on their own computers in the cloud: Claude Duet and Claude's custom connectors, Meta Muse,
Grok, Manus, Poke and Lindy. They cannot start a program on your computer. Instead, video-chain listens on
your computer over HTTP, and a tunnel gives it a public address the agent can reach.

You stay in charge the whole time:

- **Each agent gets its own key.** You can take one agent's key away without touching the others.
- **No key can approve a post.** When the agent asks to approve one, the approval page opens in the browser
  on *your* computer, with the video and the exact text. Nothing goes out until you click Approve there.
- **Your network passwords and tokens never leave your computer.** The agent only sees what the tools return.

Your computer must be on, with video-chain and the tunnel running, while the agent works.

## 1. Make a key for the agent

In a terminal:

```
videochain agents add Duet
```

The key (it starts with `vck_`) is shown **once**. Copy it into the agent's connector settings in step 4.
Never paste it into a chat message. video-chain keeps only a fingerprint of it, so it cannot show it again;
if you lose it, revoke it and make a new one.

```
videochain agents list            # who has a key
videochain agents revoke Duet     # that key stops working at once
```

## 2. Start video-chain in HTTP mode

```
videochain-mcp --http
```

It listens on `http://127.0.0.1:8790/mcp`, only on this computer. Leave the window open.

## 3. Open a tunnel

The tunnel gives your computer a public `https://` address that forwards to port 8790. Pick one:

| Tunnel | Cost | Address | Good for |
|---|---|---|---|
| [ngrok](https://ngrok.com/download) | Free plan | One fixed address on the free plan | Most people |
| [Tailscale Funnel](https://tailscale.com/kb/1223/funnel) | Free | Fixed `*.ts.net` address | People who already use Tailscale |
| [Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/) | Free | Your own domain | People with a domain on Cloudflare |
| Cloudflare quick tunnel | Free, no account | A new random address each time | A quick try only |

With ngrok, after signing up and copying your fixed domain from its dashboard:

```
ngrok http 8790 --url=your-name.ngrok-free.app
```

Then restart video-chain with that name, so it accepts requests sent to it (this protects against DNS
rebinding):

```
videochain-mcp --http --public-host your-name.ngrok-free.app
```

A quick try with Cloudflare, no account needed (the address changes every time):

```
cloudflared tunnel --url http://127.0.0.1:8790
```

It prints an address like `https://random-words.trycloudflare.com`. Restart video-chain with
`--public-host random-words.trycloudflare.com`.

Use a fixed address for everyday use: with a random one, you would have to remove and re-add the connector
in the agent every time.

## 4. Add the connector in your agent

The connector address is your tunnel address plus `/mcp`, for example
`https://your-name.ngrok-free.app/mcp`. The key goes in as a bearer token: a header named `Authorization`
with the value `Bearer vck_...`.

**Claude (claude.ai, Claude Desktop, and Claude Duet).** Settings > Connectors > Add custom connector.
Give it the name video-chain and the address. Put the key in the connector's request header or API key
setting. Claude Duet uses the connectors on your Claude account; this has not been tested with Duet yet,
so if Duet does not list video-chain, check Duet's own connector settings. Claude asks before each tool;
leave `publish` on "ask every time".

**Meta Muse.** Ask Muse in the chat to add a custom connector for an MCP server, and give it the address.
When it asks for authentication, enter the key in its connector form, not in the chat. Muse asks you before
every action that writes or publishes.

**Grok.** grok.com/connectors > New connector > Custom. Give it the address and, if it offers a header,
the key.

**Manus, Poke, Lindy, Perplexity.** Each has an "add MCP server by URL" form with a place for a bearer
token or header. Use the address and the key.

**ChatGPT and the Gemini app** only accept connectors that sign in with OAuth. video-chain does not offer
OAuth yet, so they cannot use HTTP mode today. ChatGPT's desktop app can use video-chain on your own computer
instead: see [chatgpt.md](chatgpt.md).

## 5. Use it

Put the finished video in your videos folder: `Videos/video-chain` in your home folder (or the folder in
`VIDEOCHAIN_VIDEOS`). An agent in the cloud cannot see your files, so it lists that folder with the `videos`
tool and picks the video by name.

Then talk to the agent as usual: "Post the bread video on YouTube and TikTok, private". It adds the video,
writes the text, and asks to approve. The approval page opens on your computer. You approve there, and it goes
out. The agent then gives you the link.

## What protects you

- The server listens on `127.0.0.1` only. Nothing reaches it except through your tunnel.
- Every request needs a valid key. A missing or wrong key gets `401` and nothing else.
- Requests are accepted only for `127.0.0.1`, `localhost` and the public name you gave (DNS rebinding).
- Each key may make 120 requests a minute, so a looping agent cannot burn your networks' daily limits.
- `agent-audit.log` in the settings folder records each request: time, agent name, path and result. It
  never holds keys, video text or anything you sent.
- Approval happens only on your computer's browser, at a one-time address the agent never sees.
- Keys are stored as SHA-256 fingerprints in `agent-keys.json`. A copy of that file is useless to a thief.

## Turning it off

Close the `videochain-mcp --http` window and the tunnel. To stop one agent for good, revoke its key and
remove the connector in the agent.
