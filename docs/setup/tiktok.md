# Connect TikTok

Time: about 30 minutes, more if you have no website yet. Background facts:
[docs/platforms/tiktok.md](../platforms/tiktok.md).

This guide was followed from start to finish on Dec 9 2026 with a Sandbox and a test account: a private
post was published, and it appeared on the account behind the lock (private videos). TikTok changes these
screens often: if one looks different, trust the screen and
[tell us](https://github.com/moisesvivass/video-chain/issues).

## The limit to know first

**With your own app, every TikTok post is private, and your TikTok account must be set to private while you
post.** Treat TikTok as a test for now.

These are TikTok's rules for an app it has not audited:

- Every post arrives private (TikTok calls it `SELF_ONLY`). Only you see it, under the lock tab on your
  profile.
- The account must be a private account at the moment of posting. If it is public, TikTok refuses with
  `unaudited_client_can_only_post_to_private_accounts`. video-chain checks this before you approve: with a public
  account it asks you to make the account private or to send the video as a draft.
- At most 5 accounts can post through the app per day.

**Setting a real account to private has consequences.** New followers must be approved by you, and people
who do not follow you stop seeing your videos while it is private. If your account has an audience, do not
switch it: create a second TikTok account for testing and use that one in this guide.

Public posting needs TikTok's audit (https://developers.tiktok.com/application/content-posting-api). TikTok
audits apps made for a wide audience. Its guidelines give "a utility tool to help upload contents to the
account(s) you or your team manages" as an example of an app it does not accept. So a personal app is
unlikely to pass. So video-chain refuses a public TikTok post before you approve it. If TikTok did audit your
app, set `audited_app = true` (see [the settings](#settings-for-each-video)): each post can then be public when
you choose `public` for it. The most private option stays the default.

**Or send it as a draft.** With `inbox = "true"` (see [the settings](#settings-for-each-video)), video-chain sends
the video to your TikTok app instead of posting it. TikTok notifies you on your phone; you open the draft, paste
the text and choose who sees it, then post it there. Your account can stay public, and the post can be public. The
draft carries the video only: TikTok takes no text with it and adds your app's name as a hashtag, so the approval
page and the chat give you the text to paste. TikTok keeps at most 5 drafts waiting at a time. Tried on Dec 11 2026
with an unaudited Sandbox app: the draft arrived in the test account's TikTok app.

## Before you start

TikTok asks every app for three web addresses: a website, a Terms of Service page and a Privacy Policy page.
They must be real pages that open in a browser. If you have no website:

- Make a free one-page site, for example with [Google Sites](https://sites.google.com) (no code needed).
  Create three pages: a home page that says what you use the app for, a terms page and a privacy page. A
  few honest sentences on each are enough for the Sandbox: the app posts your own videos to your own
  account, and it collects nobody else's data.
- Publish the site and keep the three addresses at hand.

For the Sandbox the pages only need to exist. TikTok checks that you own them only for a production app.

## 1. Create the app and its Sandbox

1. Sign up at https://developers.tiktok.com. Click your profile icon, then **Manage apps**, then
   **Connect an app**. When it asks for the app owner, choose your individual account. TikTok recommends an
   organization for real products; an individual account is enough for your own posts.
2. A new app has no review yet, so work in a **Sandbox**: switch the toggle beside the app name to
   **Sandbox**, press **Create Sandbox**, give it any name and **Confirm**. The Sandbox has its own Client
   key and Client secret, different from Production; use the Sandbox ones.
3. In the Sandbox, fill in the app details: a 1024x1024 icon (JPEG or PNG), an app name (for example
   `yourname-video-chain`), a category (Photo & Video), a short description, the Terms of Service URL and
   the Privacy Policy URL from "Before you start", platform **Desktop**, and your website address. Choose
   Desktop and not Web: only a Desktop app may use an `http://localhost` redirect.
4. **Add products**: **Login Kit** and **Content Posting API**.
   - Login Kit > Redirect URI > **Desktop** tab: `http://localhost:8765/callback`, exactly as written.
   - Content Posting API: turn on **Direct Post**. That adds the `video.publish` scope.
5. **Add scopes**: `video.upload` (sends a draft to your TikTok app) and `video.list` (the chain reads public posts
   back with it).
6. Press **Apply changes**.
7. **Sandbox settings > Target users > Add account**, and log in with the TikTok account that will post.
   A login with an account that is not a target user fails. **The account can take up to an hour to appear
   as a target user.** If connecting fails right after this step, wait and try again.
8. Set that account to private: in the TikTok app, Settings and privacy > Privacy > **Private account**.
   Read the warning under "The limit to know first" before you do this on an account with an audience.
9. Note the Sandbox **Client key**. The **Client secret** appears with the eye icon. Copy it alone, and
   only at the moment you paste it: into the extension's settings, or into the command line when it asks.
   Do not save it in a document or send it to anyone.

> **Using the desktop extension? Stop here.** Paste the two values into the TikTok boxes of the setup page
> (ask in the chat: "Set up video-chain") and press **Connect TikTok**. Or paste them into **Settings >
> Extensions > video-chain**, save, quit and reopen Claude, then ask: "connect my TikTok". In the browser tab, log in with the account you added as a
> target user and allow access. Then go back to
> [the extension guide](desktop-extension.md#2-connect-your-networks-on-the-setup-page). Step 2 on this
> page is for the command line.

## 2. Tell the chain (command line)

```toml
[platforms.tiktok]
enabled = true
account = "my-tiktok"           # any label you like
client_id = "YOUR_CLIENT_KEY"
```
```
uv run videochain connect tiktok
```
Paste the client secret when asked, log in to TikTok in the browser, allow access.
`uv run videochain doctor` should show `ok tiktok`.

## Good to know

- **Where the post is.** A private post is on your profile under the lock tab. Nobody else sees it.
- **"Live, not checked".** A private post cannot be read back: TikTok's API shows only public videos.
  video-chain shows it as *live, not checked* once TikTok reports the post complete, and the history says
  `checked nothing`. Look under the lock tab to be sure.
- TikTok cannot schedule through the API: the post waits on your computer and goes out at its time if the
  computer is on and your chat app is open (or when `tick` runs, on the command line).
- TikTok processes a video after upload; the target shows `processing` until TikTok finishes. Ask to
  publish it again a minute later. On the command line, run `videochain publish TARGET` again, or let
  `tick` check.
- If a publish fails for a reason you can fix (the account was public, say), fix it, then try it again:
  in the chat, ask to retry the post; on the command line, `videochain retry TARGET`. You approve it again.
- TikTok's refresh token changes every time it is used; the chain stores the new one automatically.

## Settings for each video

Set them in your settings file under `[platforms.tiktok.options]`, or for one video with
`--option tiktok.NAME=VALUE` on `add`. In the chat, tell the agent. The settings are `is_aigc` (true when
the video is made with AI), `brand_organic_toggle` (true when it promotes your own business),
`brand_content_toggle` (true for a paid partnership; TikTok never lets that be private, so without an audit send
it as a draft), `disable_comment`, `disable_duet`, `disable_stitch` (each true or false),
`video_cover_timestamp_ms` (which millisecond of the video is the cover), `audited_app` (true only if
TikTok audited your app) and `inbox` (true sends a draft to your TikTok app instead of posting; the other
settings then do not apply, because you choose them in the app).
