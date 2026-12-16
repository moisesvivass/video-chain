# Approve from your phone

When an agent works on its own (a morning routine in Claude Duet, Meta Muse, Grok Bot or any other), it prepares
your posts and tells you they are ready. With a paired phone you approve them there, wherever you are, on the same
review you see on your computer: the video, each network's exact post, who will see it.

Your computer must be on, with video-chain running. Nothing goes through anyone's server but Tailscale's private
network between your own devices.

## Set it up once

1. **Install Tailscale** on this computer and on your phone, and sign in to the same account on both
   ([download](https://tailscale.com/download)). In the Tailscale admin console, turn on HTTPS certificates
   (DNS page, "HTTPS Certificates").
2. **Find this computer's name** in your network: `tailscale status` shows it, like `my-pc.tail1234.ts.net`.
3. **Start video-chain with the phone page**, for example in HTTP mode for cloud agents:

   ```
   videochain-mcp --http --phone-host my-pc.tail1234.ts.net
   ```

   It says where to pair a phone (`http://127.0.0.1:8791`) and where the phone approves.
4. **Share that port with your own devices only:** `tailscale serve --bg 8791`. Use `serve`, never `funnel`:
   Funnel puts the page on the open internet, and video-chain refuses every request that comes that way.
5. **Pair the phone.** On this computer open `http://127.0.0.1:8791`, press **Pair a phone** and scan the code
   with the phone's camera. Give the phone a name. The code works once, for five minutes. Pair only a phone nobody
   else uses.
6. **Keep the page on the phone's home screen:** `https://my-pc.tail1234.ts.net`.

To try the phone page on this computer first, without Tailscale, use `--phone-host localhost` and open
`http://localhost:8791` after pairing from `http://127.0.0.1:8791`.

## Every day

Your agent says something is waiting. Open the page on your phone, look at the post, and press **Post now** (or
**Schedule**). It goes out by itself. Switch a network off to leave it out. To change something, tell your agent:
the changed post comes back to the page, and the old one can no longer be approved.

## If you lose the phone

On this computer, open `http://127.0.0.1:8791` and press **Remove** next to it. Its key stops working at once.

## What keeps it safe

- Only a paired phone opens the page. A link that leaks, in a chat, a notification or an agent's log, opens
  nothing without the phone's own key, kept in a cookie no script can read.
- The page has its own port. An agent key is worth nothing there, and the phone's key is worth nothing to the
  agents' server.
- Only requests through Tailscale Serve reach the phone's side. Pairing and removing a phone work only from
  this computer itself.
- Each yes is bound to exactly what the phone showed, and records which phone gave it.

The details are in [decision 0007](../decisions/0007-approval-from-a-phone.md) and [SECURITY.md](../../SECURITY.md).
