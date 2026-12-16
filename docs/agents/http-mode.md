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

An agent that only needs to look, such as an assistant that answers "what is going out this week?", gets a
key that can only look:

```
videochain agents add Muse --read-only
```

With it, the agent sees what is planned and how each post ended (`status`, `show`, `videos`). Every tool that
adds, changes, approves or sends refuses, and says so in plain words. Give this kind of key to any agent that
reads text written by strangers, like comments or emails: such text can try to give the agent orders, and with
this key there is nothing it can make the agent do here. To let the agent do more later, revoke the key and
make a new one without `--read-only`.

## 2 and 3 in one step

Install one tunnel program and sign in to it once: [ngrok](https://ngrok.com/download) (free plan, a fixed
address) or [Tailscale](https://tailscale.com/download) with Funnel turned on. Then:

```
videochain-mcp --tunnel
```

It starts video-chain in HTTP mode, opens the tunnel, sets the public address by itself and prints the line to
paste into your agent:

```
video-chain is ON for your agents, through ngrok.
Connector address: https://your-name.ngrok-free.app/mcp
```

Close the window (Ctrl+C) and the tunnel closes with it. Pick the tunnel by name with `--tunnel ngrok`,
`--tunnel tailscale` or `--tunnel cloudflare` (a quick try: its address changes every time, so the agent must add the
connector again). With a fixed ngrok domain, add `--tunnel-name your-name.ngrok-free.app`, or set it once in
`VIDEOCHAIN_TUNNEL_NAME`. video-chain only starts the tunnel program and reads the address it prints; your ngrok or
Tailscale login stays in that program and never passes through video-chain.

Then go to step 4. The steps below do the same by hand.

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
`https://your-name.ngrok-free.app/mcp`. Agents connect in one of two ways:

- **The agent asks only for the address** (Claude, Claude Duet, Meta Muse). When you add it, the agent opens
  a video-chain page in your browser: "Let Claude use video-chain?". It names the site the agent signs in from.
  Type the key you made for that agent and press **Allow**. That is the only place the key goes.
- **The agent has a field for a header or token** (Grok, Manus, Poke, Lindy, Perplexity). The key goes in as a
  bearer token: a header named `Authorization` with the value `Bearer vck_...`.

**Claude (claude.ai, Claude Desktop, and Claude Duet).** Settings > Connectors > Add custom connector. Give it
the name video-chain and the address, then allow it on the page that opens. Claude Duet uses the connectors on
your Claude account. Claude asks before each tool; leave `publish` on "ask every time".

**Meta Muse.** Settings > Connectors > Add custom connector, with the address, then allow it on the page that
opens. Muse asks you before every action that writes or publishes.

**Grok.** grok.com/connectors > New connector > Custom. Give it the address and, if it offers a header,
the key.

**Manus, Poke, Lindy, Perplexity.** Each has an "add MCP server by URL" form with a place for a bearer
token or header. Use the address and the key.

**ChatGPT and the Gemini app** only accept connectors that sign in with OAuth. video-chain offers it, as for
Claude, but neither has been tried with it yet. ChatGPT's desktop app can also use video-chain on your own
computer: see [chatgpt.md](chatgpt.md).

## 5. Approve where you are

By default the approval page opens on your computer. To approve in the agent's own chat instead, on your
phone or anywhere, trust that agent with the approval card:

```
videochain agents trust Duet
```

Its app then shows you the card, and you answer it. Give this only to an agent whose app shows the card to you
and never answers it by itself. `videochain agents trust Duet --off` brings the page back. A new key for the agent
starts without it.

Where the card shows: in a normal Claude chat on the web, the desktop app and the phone app, with the
video-chain connector on (tested Dec 2026). Agent views such as Claude Duet or Cowork do not show cards yet,
so the call waits there until it times out. Let the agent prepare the post, then ask in a normal Claude chat:
"Use video-chain: ask me to approve the TikTok draft of my-video."

## 6. Use it

Put the finished video in your videos folder: `Videos/video-chain` in your home folder (or the folder in
`VIDEOCHAIN_VIDEOS`). An agent in the cloud cannot see your files, so it lists that folder with the `videos`
tool and picks the video by name.

Then talk to the agent as usual: "Post the bread video on YouTube and TikTok, private". It adds the video,
writes the text, and asks to approve. The approval page opens on your computer. You approve there, and it goes
out. The agent then gives you the link.

## What protects you

- The server listens on `127.0.0.1` only. Nothing reaches it except through your tunnel.
- Every request needs a valid key, or a sign-in made with one. A missing or wrong key gets `401` and nothing
  else.
- A sign-in needs the agent's key, typed on video-chain's own page. That page runs no script and cannot be
  shown inside another site. It takes no answer sent from another site and ends after five wrong keys.
- A key made with `--read-only` can only look. The check runs on video-chain, on every call, whatever the
  agent's app says about itself.
- An agent may name itself by the address of a document on its own site, as MCP now asks, instead of
  registering. video-chain fetches that document only from a public https site: never from this computer,
  your home network or a cloud's internal addresses. It follows no redirects, reads at most 5 KB, and accepts
  the document only if it names that exact address and returns only to https sites. The fetch goes out from
  your computer, so that site sees your internet address, as any site you visit does. Anyone who knows your
  tunnel's address can start one, which is why at most 20 new documents are fetched a minute and a failed
  address waits a minute. Keep the tunnel's address to yourself and your agents.
- Every answer to a sign-in names video-chain as its sender (`iss`, RFC 9207), so an agent signed in to
  several places is never handed a code from the wrong one.
- A key is tied to the site its agent first signed in from. If a page made by someone else would send it
  anywhere else, the sign-in is refused. To move an agent, revoke its key and make a new one.
- Revoking a key, or making a new one, ends every sign-in made with it at once. Sign-ins last an hour and
  renew themselves. A renewal token that is used twice ends the whole sign-in.
- The sign-in pages, and requests without a key, have their own limits for each sender. A stranger who floods
  them cannot crowd out your agents.
- Requests are accepted only for `127.0.0.1`, `localhost` and the public name you gave (DNS rebinding).
- Each key may make 120 requests a minute, so a looping agent cannot burn your networks' daily limits.
- `agent-audit.log` in the settings folder records each request: time, agent name, path and result. It
  never holds keys, video text or anything you sent.
- Approval happens only on your computer's browser, at a one-time address the agent never sees.
- Keys are stored as SHA-256 fingerprints in `agent-keys.json`, and sign-in tokens likewise in
  `agent-sign-ins.json`. A copy of either file is useless to a thief.

## Turning it off

Close the `videochain-mcp --http` window and the tunnel. To stop one agent for good, revoke its key and
remove the connector in the agent.
