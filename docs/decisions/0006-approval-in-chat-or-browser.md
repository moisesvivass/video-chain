# 0006: A person approves every post, in the chat or in the browser

Supersedes [0004](0004-person-approves.md). Changed on Dec 10 2026 (0.2.1): see the last section.

**Context.** Decision 0004 made `approve` an interactive terminal command with a code typed back. That
holds for a person who lives in a terminal. It fails for the people the chain is now built for: a creator
who uses a desktop chat app has no terminal and no `videochain` command, so nothing could ever be approved
or published. Three things changed since 0004. The chain has an MCP server, so agents drive it. MCP has
form elicitation, which lets a server ask the person a question through the chat app's own interface,
where the model cannot answer. And many apps cannot show such a form for a server that runs on the
person's computer: reports from Dec 2026 say Claude Desktop does not show one for a desktop extension.

**Decision.** A person still approves every post, and the approval is still bound to a digest of exactly
what was shown; any later change voids it. What changes is where the person answers. There are three ways,
and all show the same review screen:

- **An approval card in the chat.** The MCP `approve` tool asks the app to show the exact post (MCP form
  elicitation). Only an accepted card with the box ticked approves. A declined, closed or timed-out card is
  not an approval.
- **An approval page in the browser.** When the app cannot show a card, the tool opens a page on the
  person's own computer (`http://127.0.0.1:<port>/...`) with the video preview and two buttons, Approve and
  Not now. The page is served on the loopback address only.
- **The terminal.** `videochain approve TARGET` works as in 0004: an interactive terminal and a code typed
  back.

The `approve` tool never takes the approval as an argument, and there is no flag, setting or environment
variable that approves. An agent is never offered a "confirmed" value it could set by itself. A client that
can show neither a card nor a page gets a refusal, never an approval. `resolve` and `accept` stay on the
command line: the person looks at the network first.

**Cost.** The guarantee now rests on more than the chain's own code. A chat app built to answer cards by
itself, or a program that controls the person's browser, could approve without them; SECURITY.md says so.
The approval page is a small web server on the person's computer, which is new surface to keep safe:
loopback only, and it must accept an answer only from its own page. A card can time out before a slow
reader answers, and the person has to ask again. Every post still needs a person once, and batch approval
is still not offered.

**Changed in 0.2.1: the page is the default, and the card is opt-in.** An audit showed that the card is
answered by the client, not by a person: a program holding an agent key in HTTP mode accepted its own card
and published. Local apps can also be set to accept cards with nobody there. So `approve` opens the page
everywhere. A person who trusts their app can start the server with `--approval-cards`; over HTTP a card is
never offered. `resolve` and `accept` are tools since 0.2.0, and ask on the same kind of page.

**Changed in Dec 2026: an agent the person trusts gets the card.** Agents now work where the person is, in Claude
Duet's chat or on a phone, so a page on the computer misses them. `videochain agents trust NAME` lets that one
agent's app show the card. It is the person's call, made for each agent, and a new key starts without it.
Other agents keep the page.

**Changed in 0.3: approving on the page posts it.** Before, the person approved and then went back to the chat to
ask for the post, which added a second yes that decided nothing. The page's button now starts the upload (or
leaves the post waiting for its time). The answer is still bound to the digest of what was shown. A card or a
terminal approval still needs `publish` after it.

Also in 0.3.0: one page asks about every network of a video. A live test with three networks opened three
pages for one decision. `approve` now takes a list of targets of the same video, the page shows each post in
full with a switch to leave it out, and every post is still approved by its own digest. A card still asks about one.
