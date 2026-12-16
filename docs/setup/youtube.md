# Connect YouTube

Time: about 20 minutes, once. Background facts: [docs/platforms/youtube.md](../platforms/youtube.md).

**What you get.** video-chain uploads your video to your channel. It is private unless you ask for public or
unlisted. A private video does not show on your channel page: you find it in YouTube Studio > Content. You
can upload 100 videos a day.

## Before you start

- **The Google account that owns the channel.**
- **A YouTube channel on that account.** A Google account does not have one until you create it. If you have
  none: sign in at https://www.youtube.com, click your profile picture, then **Settings**. In the
  **Account** section choose **Add or manage channel(s)**, then **Create a channel**.

Google changes these screens from time to time. If one looks different, trust the screen and
[tell us](https://github.com/moisesvivass/video-chain/issues) so the guide can be corrected.

## 1. Create the Google Cloud project and turn on the API

1. Go to https://console.cloud.google.com/ and sign in with the channel's Google account. Accept the terms
   if Google asks. It is free and needs no payment card.
2. Create a project: open the project picker at the top of the page and choose **New project**. Any name,
   for example `video-chain`. Make sure the new project is the one selected at the top.
3. Open the menu (the three lines at the top left), then **APIs & Services > Library**. Search for
   **YouTube Data API v3**, open it and click **Enable**.

## 2. Set up the consent screen

This is the screen Google shows you when you sign in to your own app.

1. Open the menu, then **Google Auth Platform > Branding**, and click **Get started**.
2. **App Information:** an app name (for example `video-chain`) and your email as the support email.
   **Next**.
3. **Audience:** choose **External**. **Next**.
4. **Contact Information:** your email. **Next**.
5. **Finish:** tick the agreement, then **Continue** and **Create**.
6. Open **Audience** in the left menu and press **Publish app**, then confirm. The status must read
   **In production**.

**Do not skip step 6.** While the app is in **Testing**, Google shows **Access blocked** instead of its sign-in
to any account that is not on the app's list of test users, yours included. And for one that is, it ends the
sign-in after 7 days. An app in production that only you use needs no
review by Google. Google shows a warning that the app is unverified when you sign in, which is expected for
your own app.

You can leave **Test users** empty: that list only matters while the app is in Testing. If the channel
belongs to a Google Workspace organization, you can choose **Internal** instead of External in step 3; it
has no 7-day limit either and has no Publish step.

## 3. Create the client

1. Open **Clients** in the left menu and click **Create client**.
2. Application type: **Desktop app**. Any name. Click **Create**.
3. A window shows the **Client ID** and the **Client secret**. **Copy both now.** Google shows the full
   secret only this once. Paste them straight into where they go (the next box, or step 4). Do not save
   them in a document or send them to anyone.

If you lose the secret, open the client on the **Clients** page and click **Add secret** to make a new one.

A Desktop app client needs no redirect address. video-chain uses `http://localhost:8765/callback`, which
Google allows for desktop clients without registering it.

> **Using the desktop extension? Stop here.** Paste the two values into the YouTube boxes of the setup page
> (ask in the chat: "Set up video-chain") and press **Connect YouTube**. Or paste them into **Settings >
> Extensions > video-chain**, save, quit and reopen Claude, then ask: "connect my YouTube". Read [the screens you will see](#the-screens-you-will-see-when-you-connect)
> below, then go back to [the extension guide](desktop-extension.md#2-connect-your-networks-on-the-setup-page).
> Steps 4 and 5 on this page are for the command line.

## The screens you will see when you connect

Whether you connect from the chat or from the command line, a browser tab opens on Google's sign-in page.

1. Choose the Google account that owns the channel.
2. Google shows **Google hasn't verified this app**. This is normal: it is your own app, and only you use
   it. Click **Advanced**, then **Go to video-chain (unsafe)**, with the app name you chose in place of
   `video-chain`.
3. On the next screen, **tick both boxes**: upload videos, and view your YouTube account. video-chain
   needs the second one to read the post back and check it. If you leave one unticked, the connection
   fails.
4. Click **Continue**. Then go back to where you started: it says whether it worked, and the name of the
   channel it connected.

## 4. Tell the chain (command line)

In your settings file:
```toml
[platforms.youtube]
enabled = true
account = "my-channel"          # any label you like
client_id = "1234-abc.apps.googleusercontent.com"
```
Then:
```
uv run videochain connect youtube
```
Paste the client secret when asked (it is stored in your OS keyring, not in the file). A browser opens:
follow [the screens above](#the-screens-you-will-see-when-you-connect). The terminal says
`Connected youtube account my-channel`.

`uv run videochain doctor` should show `ok youtube`.

A **401** right after the browser step almost always means the client secret was pasted wrong (the input is
hidden, so nothing shows). Run `uv run videochain connect youtube --new-secret` and paste it again.

## 5. A first private upload (command line)

```
uv run videochain add VIDEO.mp4 --to youtube --visibility private
uv run videochain draft 1
uv run videochain approve 1     # type the code it shows to approve exactly what you read
uv run videochain publish 1     # uploads (a terminal approval does not send it); YouTube then processes it
uv run videochain publish 1     # a minute later: continues it, reads it back, marks it verified
```
`videochain tick` does the same for every target that is due.
The video is in YouTube Studio > Content (a private video never shows on the public channel page).

## Good to know

- One Google Cloud project can upload 100 videos a day. When that runs out, targets pause until midnight
  Pacific time and continue on their own.
- A public upload works from your own unverified project. YouTube lifted the rule that locked such uploads
  to private on Nov 2 2026.
- A scheduled video is uploaded as private with a publish time; YouTube makes it public at that time. Set
  the target's visibility to `public` for a scheduled video.
- Unless you say otherwise, every upload declares the video as not made for kids and as not containing
  realistic AI-generated content. If either is true, say so when you add the video. In the chat, tell the
  agent. On the command line, use `--option youtube.synthetic_media=true` or
  `--option youtube.made_for_kids=true`. To make it the default for every video, put it in your settings
  file:

  ```toml
  [platforms.youtube.options]
  synthetic_media = true
  ```

  The options YouTube reads are `made_for_kids`, `synthetic_media`, `paid_placement`, `notify_subscribers`
  and `category_id`. A misspelled name is refused on the review screen instead of being ignored.
