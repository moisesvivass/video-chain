# Use video-chain in Claude Desktop

You install video-chain as an extension in Claude Desktop, then ask in the chat: "publish this video on
YouTube and TikTok". Nothing goes out until you approve the exact post, and each post goes out once. It runs
on your own computer, so your sign-ins and keys stay there.

The extension works in **Claude Desktop on Windows and on a Mac** with Apple silicon (M1 or newer) and
macOS 14 or newer. It does not work in the Claude website, the phone app, or other desktop chat apps. For other apps, see [the agent guides](../agents/README.md).

## How long it takes

| Part | Time | Terminal? |
|---|---|---|
| Install the extension and fill in its form | 5 to 10 minutes, mostly waiting | No |
| Create your developer app for YouTube | About 20 minutes | No |
| Create your developer app for Instagram | About 30 minutes, more if your Instagram is a personal account | No |
| Create your developer app for TikTok | About 30 minutes, more if you have no website | No |

For all three networks, plan **two to three hours**, done once. With YouTube alone you can publish your
first video in about 45 minutes. Start there.

What you get on each network, and its limits, is in the
[table in the main README](../../README.md#what-you-get-on-each-network). Read it before you spend time on
TikTok: with a personal app, TikTok posts stay private.

The steps on this page have not been followed from start to finish in Claude Desktop with a real account
yet. If a step does not match what you see, look in [troubleshooting](../troubleshooting.md).

## 1. Install the extension

You need Claude Desktop, signed in, and an internet connection.

1. Download
   [video-chain.mcpb](https://github.com/moisesvivass/video-chain/releases/latest/download/video-chain.mcpb).
2. In Claude Desktop, open **Settings > Extensions**. If your Settings has no Extensions row, open
   **Settings > Desktop app** and press **Manage** next to Extensions.
3. Drag the downloaded file onto that page. Claude shows a preview of the extension.
4. Press **Install** and confirm.

**The first start needs the internet and a few minutes.** Claude Desktop downloads Python and the libraries
video-chain uses. You install nothing else yourself. If the extension shows an error right after
installing, wait a few minutes, then quit Claude and open it again.

## 2. Fill in the form

Open the extension's settings: **Settings > Extensions > video-chain**. Every field is optional, so
you can fill in one network now and the others later.

| Field | What to enter |
|---|---|
| **video-chain folder** | Where it keeps your settings and the list of your posts. Keep the default. |
| **Your timezone** | Leave it empty to use your computer's own. To use another, write its name from the [timezone list](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones), exactly like `America/Toronto` or `Europe/Madrid`. Not `EST`, not `GMT-5`. It is used for scheduled times. |
| **YouTube: client ID** and **client secret** | From step 3, the [YouTube guide](youtube.md) |
| **Instagram: Meta app ID** and **app secret** | From step 3, the [Instagram guide](meta.md) |
| **TikTok: client key** and **client secret** | From step 3, the [TikTok guide](tiktok.md) |

The values go from this form straight to video-chain. They never pass through the chat, so the AI never sees
them.

If the chat later says a field is empty and you did fill it in, quit Claude completely and open it again: the
form is read when the extension starts.

## 3. Create a developer app for each network

Each network asks you to create your own free developer app. It gives you two values to paste into the form
from step 2. Follow one guide at a time:

- [YouTube](youtube.md)
- [Instagram](meta.md)
- [TikTok](tiktok.md)

Each guide has a box that says **Using the desktop extension? Stop here.** Stop at that box and come back
to this page. The rest of each guide is for the command line.

## 4. Check the setup and connect your accounts

Start a new chat and ask:

> Set up video-chain

**Claude asks before using each tool; allow it.** The answer lists what is ready and what is missing.

Then, for each network whose keys you entered, ask:

> Connect my YouTube

A browser tab opens on the network's sign-in page. Sign in with the account you post from and accept what it
asks. **Then go back to the chat and say you finished.** Claude answers with the name of the account it
connected: check that it is the one you post from. Take your time, but finish within five minutes: after that
the sign-in is dropped and you ask again.

On the Google sign-in, expect a warning screen that says **Google hasn't verified this app**. That is normal
for an app you made yourself. The [YouTube guide](youtube.md#the-screens-you-will-see-when-you-connect) says
what to click.

**After a network connects, clear its secret field** in the form from step 2 and save. video-chain has already
moved the secret into your computer's password store (Windows Credential Manager or the macOS Keychain), so
the form does not need to hold a second copy. Leave the client ID, app ID and client key fields filled in.

## 5. Publish a video

Ask in the chat, with the video's full path and a line about what the video is:

> Publish "C:\Videos\bread.mp4" on YouTube and TikTok. It's a 30-second recipe for no-knead bread.

**The easiest way: the videos folder.** Put the finished video in the `video-chain` folder inside your
**Videos** folder (video-chain makes it the first time you ask), then just say its name: "publish bread.mp4 on
YouTube". Dragging the video into the chat does not work: video-chain reads the file from your disk.

**Or give its full path.**

- **Windows:** right-click the video and choose **Copy as path**. Paste it into the chat.
- **Mac:** right-click the video, hold the **Option** key, and choose **Copy "name" as Pathname**. Paste it
  into the chat.

**Say who should see it.** If you do not, each network gets its most private setting: the YouTube video is
private, and the TikTok post is private. Instagram has no private posts, so a Reel is always public. For a
public YouTube video, say so: "public on YouTube".

Claude adds the video, writes a title and caption for each network, and shows you what it wrote. Ask for any
change.

**Then you approve.** For each network, video-chain shows you the exact post: the video, the account, the
title, the text, who can see it, when, and what the post declares (made for kids, AI-made, and so on). It
opens by itself in your browser, at an address that starts with `http://127.0.0.1`, with two buttons:
**Post now** and **Not now**. The page waits an hour; after that, ask Claude to show it again.

**Approving posts it.** There is nothing else to confirm. Go back to the chat and ask how it went: Claude gives
you the link. YouTube and TikTok take a minute or two to process a video, so the first answer may be that it
is still processing. If anything about the post changes after you approve, the approval is
cancelled and you are asked again.

Where to look afterwards:

- **YouTube:** a private video does not show on your channel page. Find it in YouTube Studio > Content.
- **TikTok:** a private post is under the lock tab on your profile.
- **Instagram:** the Reel is on your profile.

## Scheduling

You can ask for a time: "publish it on YouTube tomorrow at 18:00, public".

- **YouTube** schedules by itself. video-chain uploads the video now and YouTube publishes it at that time,
  even if your computer is off.
- **Instagram and TikTok** cannot schedule through their APIs. The post waits on your computer, and
  video-chain sends it at its time **if the computer is on and Claude is open**. If not, it goes out the next
  time you open Claude, up to a day late. After that, you are asked to approve it again.

## When a post needs you

Two situations need you to look at the network yourself. Ask Claude to settle them: a page opens in your
browser with the question ([more about both](../troubleshooting.md#a-post-is-uncertain-or-mismatch)):

- **uncertain**: something failed at a moment where video-chain cannot tell whether the post went out.
- **mismatch**: the post on the network no longer matches what you approved.

## Update or remove the extension

- **Update:** download the file again from the same link and install it the same way. Your sign-ins and
  the list of your posts are kept, because they live in the video-chain folder and in your computer's
  password store. Open the form afterwards and check that your values are still there.
- **Remove:** in **Settings > Extensions**, remove video-chain. To remove everything else too, see
  [troubleshooting](../troubleshooting.md#remove-everything).

## If you already use the command line

The extension keeps its settings in the **video-chain folder** from the form, by default a folder named
`video-chain` in your home folder. The command line uses a different default folder, so the extension starts
empty. To share one set of posts and sign-ins, enter the command line's folder in the form: it is the
`settings` line that `uv run videochain doctor` prints, without the file name.

## Build the bundle yourself

From a copy of this repository, with [uv](https://docs.astral.sh/uv/) and Node.js installed:

```
uv run python scripts/build_extension.py
```

It writes `dist/video-chain.mcpb`. The bundle holds the source and the dependency list (`uv.lock`), not the
dependencies themselves: the desktop app installs them with uv the first time it starts the extension.
