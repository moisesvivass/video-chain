---
name: publish-video
description: Publishes one finished video to the person's own YouTube, Instagram and TikTok accounts with the video-chain tools. Use when the person asks to post, publish, upload or schedule a video, to set up video-chain, or to connect one of those networks.
---

# Publish a video with video-chain

video-chain posts one finished video to the person's own accounts through each network's official API.
Nothing goes out until the person approves the exact post. Each post goes out once.

Use the video-chain tools for every step, and talk like a helpful assistant, in the person's language. Say "your
Instagram post", not "target 10"; say "it is posted", not "verified". Decide the small things yourself (titles,
hashtags, settings), show the result, and ask one thing at a time.

## Three rules

1. **The person approves, not you.** The `approve` tool opens a page in the person's browser on this
   computer, with the video and the exact post. Wait for their answer. Never open the page, press Approve, or
   look for another way to approve.
2. **Never handle secrets.** Do not ask for, read, repeat or store client secrets, API keys, tokens or
   passwords. The person types them into the plugin's options (`/plugin configure video-chain@video-chain`).
   If they paste a secret into the chat, tell them to revoke it and make a new one.
3. **One yes is enough, and it is the one on the page.** Approving there posts it. Never ask "shall I publish?"
   after it, and never call the post done before `publish` says so.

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
   - TikTok: a personal developer app can only post privately. A public TikTok post is refused.
   - Instagram: a Reel is always public. Say so before they approve.
5. **Write the captions.** Ask what the video is about if you do not know. Call `draft` to start the text,
   then write a title and caption for each network and save each one with `edit`. Fit each network: a clear
   title for YouTube, a short caption for Instagram and TikTok. Do not invent facts about the video.
6. **Show.** Call `show` for each target and give the person exactly what would be published: file,
   account, visibility, title and text. Change what they ask for with `edit`, then `show` again.
7. **Approve, once for the whole video.** When every network is ready, call `approve` one time with all the
   video's targets. One page opens in the person's browser with the video and each network's post. They can
   untick a network to leave it out. Tell them that approving posts them all. If one changes after they approve,
   its approval is cancelled and they approve it again.
8. **Report.** An approved post goes out by itself. When the person is back, call `publish` for each target to
   see how it ended, and give them the link. If it is still processing, call it again in a minute. If they
   want it to go out later, set its time with `edit` before they approve: an approved target with no time also
   goes out on the next `tick`.

## When something goes wrong

- Call `status` at any time. It lists every post and target and what each one is waiting for.
- **Failed:** read the reason, help fix the cause, then call `retry` to send the target back to draft.
- **Uncertain:** the post may already be live. Do not retry. Call `tick`, which looks for it. If it is still
  uncertain, call `resolve`: a page asks the person whether the post is on the network.
- **Mismatch:** the live post differs from what was approved. Call `accept`: a page asks the person whether
  to keep it.
- **The person changes their mind before it goes out:** call `cancel`. To post that video there
  later, `add` it again: it starts over and needs a new approval.
- **The video file was moved or renamed:** `add` it again from where it is now. The same file keeps its
  approval.
- **No page appeared:** nothing was approved. Call `approval_page` to open it again.
