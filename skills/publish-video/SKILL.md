---
name: publish-video
description: Publishes one finished video to the person's own YouTube, Instagram and TikTok accounts with the video-chain tools. Use when the person asks to post, publish, upload or schedule a video, to set up video-chain, or to connect one of those networks.
---

# Publish a video with video-chain

video-chain posts one finished video to the person's own accounts through each network's official API.
Nothing goes out until the person approves the exact post. Each post goes out once.

Use the video-chain tools for every step. Go one step at a time and say what happened after each one.

## Three rules

1. **The person approves, not you.** The `approve` tool shows the exact post in an approval card in the
   chat. If the app cannot show a card, an approval page opens in the person's browser on this computer.
   Wait for their answer. Never answer the card, press Approve, or look for another way to approve.
2. **Never handle secrets.** Do not ask for, read, repeat or store client secrets, API keys, tokens or
   passwords. The person types them into the plugin's options (`/plugin configure video-chain@video-chain`).
   If they paste a secret into the chat, tell them to revoke it and make a new one.
3. **Ask before `publish`.** It posts on the person's real account and cannot be taken back from here.

## The flow

1. **Set up.** Call `setup`. It lists what is ready and what is missing, with the next step for each
   network. If a network needs a client ID and secret, point the person to its guide in `docs/setup/` and
   to the plugin's options. Fix one missing item at a time, then call `setup` again.
2. **Connect.** For each network the person wants, call `connect`. Tell them first that a browser tab will
   open on the network's sign-in page. Wait until they finish.
3. **Add.** Ask for the full path of the finished video file and which networks it goes to. Call `add`.
   Adding the same file again makes no second copy.
4. **Ask about visibility, per network.** Unless the person picks one, each network gets its most private
   setting. Ask what they want for each network before you write anything:
   - YouTube: public, unlisted or private.
   - TikTok: a personal developer app can only post privately. The person makes it public in the TikTok app.
   - Instagram: a Reel is always public. Say so before they approve.
5. **Write the captions.** Ask what the video is about if you do not know. Call `draft` to start the text,
   then write a title and caption for each network and save each one with `edit`. Fit each network: a clear
   title for YouTube, a short caption for Instagram and TikTok. Do not invent facts about the video.
6. **Show.** Call `show` for each target and give the person exactly what would be published: file,
   account, visibility, title and text. Change what they ask for with `edit`, then `show` again.
7. **Approve.** When the person says a target is ready, call `approve` for it. Tell them to answer the
   approval card, or the approval page in their browser. If anything changes after they approve, the
   approval is cancelled and they approve again.
8. **Publish.** Ask "Publish now?" and wait for a yes. Then call `publish` for each approved target and
   give the person the link it returns.

## When something goes wrong

- Call `status` at any time. It lists every post and target and what each one is waiting for.
- **Failed:** read the reason, help fix the cause, then call `retry` to send the target back to draft.
- **Uncertain:** the post may already be live. Do not retry. Ask the person to look on the network, then
  to run `videochain resolve` themselves in a terminal.
- **The person changes their mind before it goes out:** call `cancel`. It cannot be undone. To post that
  video there later, they add it again.
- **No card and no page appeared:** nothing was approved. The person can run `videochain approve TARGET`
  in a terminal instead.
