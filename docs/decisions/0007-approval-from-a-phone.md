# 0007: Approving from a phone

**Status: proposed on Dec 11 2026; a first version built on Dec 12 2026** (`videochain-mcp --phone-host`, guide in
[docs/agents/phone.md](../agents/phone.md)). It extends [0006](0006-approval-in-chat-or-browser.md), whose approval
page opens only on the person's own computer.

**How the first version does it.** One server on its own port (8791) has two sides, told apart by the `Host` a
request names. The computer's side (`127.0.0.1:8791`, refused when a request came through any proxy) pairs and
removes phones. The phone's side (the computer's Tailscale name, served with `tailscale serve`) needs a paired
phone's key and the `Tailscale-User-Login` header that Serve adds and strips from what devices send, so a request
through Funnel or from the open internet is refused. Keys and pairing codes are stored only as their sha256. Five
wrong codes end the open pairing. Each approval records its way (`page`, `card`, `terminal`, or the phone's number,
name and Tailscale login). Still to check on a real phone over mobile data: which `Host` Serve forwards, and how
the video plays.

**Context.** Agents are moving off the computer: a person asks from a phone, or an agent prepares a post while
they are out. The approval page is served on `127.0.0.1`, so the post waits until they are back at the desk. A
card in the phone's chat is not the answer: the app answers it, and a program holding an agent key can do the
same (0.2.0 had that hole).

**Decision proposed.** The person opens one fixed page on their phone, kept on the home screen. It lists what
waits for them and shows the same review as the computer's page: video, account, text, who sees it, and what it
declares. Four rules make it safe:

1. **The phone is paired once, at the computer.** The local page shows a QR code, good for five minutes and one
   use. Scanning it gives that phone its own key, in a cookie no script can read. The computer keeps only the
   key's fingerprint, lists the paired phones, and removes one with a click.
2. **No link approves.** The page works only with the phone's key, so an address seen by an agent, in a chat or
   in a notification, opens nothing.
3. **It is reached through the person's own private network, not the open internet.** The first version uses
   Tailscale: the phone and the computer join the person's network, which also gives the page HTTPS. The
   page has its own port, apart from the one agents use. An agent key is worth nothing there, and the
   phone's key is worth nothing to the agents' server.
4. **What is right today stays.** An answer is bound to the digest of what was shown, works once, and expires.
   Each approval also records which device gave it.

There is no push notification in the first version. The agent says that something is waiting, and the person opens
the page. A notification, when added, says only that, and carries no link that approves.

**What could go wrong, and what stops it.**

| Threat | What stops it |
|---|---|
| An agent, a chat or a notification leaks the address | Rule 2: without the phone's key the page shows nothing |
| An agent key is stolen | It reaches the agents' port only, and cannot pair a phone or answer (rule 3) |
| The phone is lost or sold | Its screen lock first; then the person removes it on the computer, which ends its key at once |
| Someone else uses a shared tablet | Nothing, so the pairing page says to pair only a device nobody else uses |
| Someone copies the QR code | It dies after one use or five minutes, and the computer shows the name of the phone that paired |
| Another website makes the phone answer | The same checks as today: the page's own origin, and a cookie that other sites cannot send |
| The post changes while the phone shows it | The digest: the old page is refused |
| An agent with a shell on the computer pairs itself | **Not stopped.** Such a program can already type in the terminal or click the local page (SECURITY.md says so). The list of paired phones makes it visible |

**Alternatives.**
- *A public tunnel* (ngrok, Cloudflare) needs no app on the phone, but puts the page on the open internet, where
  one mistake in our checks is enough.
- *A relay run by us* is the smoothest for the person. It means a server, accounts and everyone's posts passing
  through it, which decision 0005 refused.
- *A messaging bot* (Telegram) is easy to build, but whoever holds the bot's token can answer, and the post
  passes through a third party.
- *Home Wi-Fi only* fails the main case, which is being out, and has no HTTPS.

**Cost.** The person installs Tailscale on two devices, which is a real step for a creator. The computer must be on.
A fourth place to approve has to be kept safe. The `approvals` table needs columns for the device and the way, and
the paired phones need a table, so the database changes.

**To check before building.** That Tailscale's free plan and its HTTPS cover this use; which `Host` it forwards; that
a phone plays the video at its full size over mobile data, or whether the page needs a smaller copy; and that a
waiting approval survives a restart of the server, which today it does not.

**Done when** a post prepared by an agent is approved from a phone on mobile data, on the test accounts, and each
threat in the table that says it is stopped has a test that tries it.
