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

ChatGPT and the Gemini app (web and phone) only accept connectors that sign in with OAuth. video-chain offers
it, but it has not been tried with them yet.
