# Cloud agents (Claude Duet, Meta Muse, Grok and others)

A cloud agent runs on someone else's servers, so it cannot start a program on your computer. It connects
to video-chain through HTTP mode instead.

In short:

1. You make a key for the agent with `videochain agents add NAME`. It is shown once.
2. You start video-chain on your computer with `videochain-mcp --http`.
3. You open a tunnel, so the agent can reach your computer.
4. In the agent's connector settings, you give the tunnel's address plus `/mcp`. If the agent asks only for
   the address (Claude Duet, Meta Muse), a video-chain page opens: type the key there and press Allow. If it
   has a field for a token, the key goes there. Never paste the key into a chat.

The video, your sign-ins and your network keys stay on your computer. The agent picks the video by name from
your videos folder. When the agent calls `approve`, the approval page opens in the browser on your computer.
Only you can press Post now.

The full steps are in [HTTP mode](http-mode.md).

## Let the agent work on its own

Proactive agents (Claude Duet, Meta Muse, Grok Bot, OpenAI Dots, and any other that can run a routine) check
your apps on a schedule, with nobody watching. Give yours a routine like this one, in its own words:

> Every morning at 9, look at video-chain's `agenda`. For each new video, ask me what it is about and where it
> goes. Write the posts, `add` them, and tell me what is ready to approve. Tell me what went out since last
> time, with the links.

`agenda` is one read-only call that says, each with its next step:

- the new videos in your videos folder (a renamed copy of a video already added is not new),
- the posts that wait only for your yes,
- the ones approved and going out by themselves, and the ones on their way,
- what only you can settle (an interrupted upload, a post that came out different, a sign-in that ran out),
- and what ended since the agent last looked. The agent passes back the number the last agenda gave (`since`), so
  it reports each post once.

What stays the same when the agent runs alone:

- **Only you approve.** The agent is told never to open an approval page when nobody is there to answer it.
  It tells you, in its own chat, that a post is ready, and asks for your approval when you are with it.
- **Nothing public without your yes.** Approved posts go out by themselves at their time; nothing else does.
- **Your keys stay on your computer.** The agent sees file names, texts and links, never a key or a token.

Your computer has to be on, with video-chain and the tunnel running, when the routine runs. If it is off, the
agent cannot reach video-chain and tries again at its next check.

ChatGPT and the Gemini app (web and phone) only accept connectors that sign in with OAuth. video-chain offers
it, but it has not been tried with them yet.
