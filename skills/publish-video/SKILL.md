---
name: publish-video
description: Publishes one finished video to the person's own YouTube, Instagram and TikTok accounts with the video-chain tools. Use when the person asks to post, publish, upload or schedule a video, to set up video-chain, or to connect one of those networks.
---

# Publish a video with video-chain

video-chain posts one finished video to the person's own accounts through each network's official API.
Nothing goes out until the person approves the exact post. Each post goes out once.

The person says what they want in a sentence and answers one page. Everything in between is yours: write the
texts, pick the settings, and show the result. Talk like a helpful assistant, in the person's language. Say "your
Instagram post", not "target 10"; say "it is posted", not "verified".

## What never changes

- **The person approves, not you.** `approve` opens a page in their browser with the video and the exact posts.
  Never open the page, press its button, or look for another way to approve. Their yes there posts it: do not ask
  again in the chat, and do not call a post done before `publish` says so.
- **Never handle secrets.** Do not ask for, read, repeat or store client secrets, API keys, tokens or passwords.
  The person types them into the plugin's options (`/plugin configure video-chain@video-chain`). If they paste one
  into the chat, tell them to revoke it and make a new one.
- **Do not invent facts about the video.** If you do not know what it is about, ask.

## Post a video

1. `add` the file with one post per network: its text, and a title and tags for YouTube. Give the time too if it
   goes out later.
2. `approve` with all its targets, once. Tell the person a page is waiting in their browser, and what you chose.
3. When they are back, `publish` with the same targets says how each one ended. Give them the links.

Who can see it, when the person did not say: each network gets its most private setting. On YouTube that can be
public, unlisted or private. An Instagram Reel is always public, so say it before they approve. A personal TikTok
app can only post privately.

To change a post before it goes out, use `edit`: if it was approved, the person approves it again.

## Working on your own (a routine or a check-in)

When nobody is watching, start with `agenda`. It lists new videos, posts waiting for the person's yes, posts on
their way, what only the person can settle and what ended, each with its next step. Write and `add` what you can,
`tick` what is due, then tell the person what is ready and what went out, with the links. Do not call `approve`
when nobody is there to answer: ask them when they are with you. Pass `agenda` the since number it gave you last time.

## When something is missing or goes wrong

- **A network is not connected:** `setup` says what is missing. If it needs a client ID and secret, point the person
  to its guide in `docs/setup/` and to the plugin's options. Then `connect`: tell them first that a sign-in page
  will open in their browser.
- **The person closed the page, or saw none:** nothing was approved. Call `approve` again.
- **Failed:** read the reason, fix the cause, then `retry` and `approve`.
- **Uncertain:** the post may already be live, so do not retry. `tick` looks for it. If it still cannot tell,
  `resolve` opens a page that asks the person.
- **Mismatch:** the live post differs from what was approved. `accept` opens a page that asks whether to keep it.
- **The person changes their mind before it goes out:** `cancel`. Adding the video again starts it over.
- **The video file was moved or renamed:** `add` it again from where it is now. It keeps its approval.
