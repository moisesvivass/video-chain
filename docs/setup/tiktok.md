# Connect TikTok

Time: about 30 minutes, plus TikTok's review if you want public posts. Background facts:
[docs/platforms/tiktok.md](../platforms/tiktok.md).

This guide was followed from start to finish on Dec 9 2026 with a Sandbox and a test account: a private
post was published, and it appeared on the account behind the lock (private videos). TikTok changes these
screens often: if one looks different, trust the screen and note the difference.

## The limit to know first

Until TikTok audits your app for the Content Posting API, every post is private (`SELF_ONLY`), your
account must be set to private when posting, and at most 5 accounts can post through the app per day.
If the account is public, TikTok refuses with `unaudited_client_can_only_post_to_private_accounts`, and
the chain says how to fix it. Public posting needs the audit: apply at
https://developers.tiktok.com/application/content-posting-api once the app works. After the audit, each
post can be public when you choose `public` for it; the most private option stays the default.

## 1. Create the app and its Sandbox

1. Sign up at https://developers.tiktok.com, then **Manage apps > Connect an app**. Ownership:
   **Individual**. App name: anything (for example `yourname-video-chain`). App type: **Other**. Press
   **Create app**.
2. A new app has no review yet, so work in a **Sandbox**: the **Sandbox** tab at the top, **Create
   Sandbox**, any name. The Sandbox has its own Client key and Client secret, different from Production;
   use the Sandbox ones.
3. In the Sandbox, fill in **Basic information**: a 1024x1024 icon, a category (Photo & Video), a short
   description, a Terms of Service URL, a Privacy Policy URL, platform **Desktop** and its website. The
   URLs must be pages you control; a simple personal site works. Only a Desktop app may use an
   `http://localhost` redirect; a Web app must use `https`.
4. **Add products**: **Login Kit** and **Content Posting API**.
   - Login Kit > Redirect URI > **Desktop** tab: `http://localhost:8765/callback`, exactly as written.
   - Content Posting API: turn on **Direct Post**. That adds the `video.publish` scope.
5. **Add scopes**: `video.list` (the chain reads public posts back with it).
6. Press **Apply changes**.
7. **Sandbox settings > Target users > Add account**, and log in with the TikTok account that will post.
   A login with an account that is not a target user fails.
8. Set that account to private: in the TikTok app, Settings and privacy > Privacy > **Private account**.
9. Note the Sandbox **Client key**. The **Client secret** appears with the eye icon: copy it alone, and
   only when the chain asks for it.

## 2. Tell the chain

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

- TikTok cannot schedule through the API: the chain waits and publishes at the time (`tick`).
- TikTok processes a video after upload; the target shows `processing` until TikTok finishes. Run
  `videochain publish TARGET` again a minute later, or let `tick` check.
- A private post cannot be read back: TikTok's API shows only public videos. The chain marks it verified
  when TikTok reports the post complete, and the history says `checked nothing`. Look for it on the
  account's private videos (the lock tab) to be sure.
- If a publish fails for a reason you can fix (the account was public, say), fix it, then
  `videochain retry TARGET` and approve it again.
- TikTok's refresh token changes every time it is used; the chain stores the new one automatically.

## Settings for each video

Set them in your settings file under `[platforms.tiktok.options]`, or for one video with
`--option tiktok.NAME=VALUE` on `add`: `is_aigc` (true when the video is made with AI), `disable_comment`,
`disable_duet`, `disable_stitch` (each true or false) and `video_cover_timestamp_ms` (which millisecond of
the video is the cover).
