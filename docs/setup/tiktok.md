# Connect TikTok

Time: about 30 minutes, plus TikTok's review if you want public posts. Background facts:
[docs/platforms/tiktok.md](../platforms/tiktok.md).

This guide follows TikTok's official documentation, but it has not been run with a real account yet. If a
screen looks different, trust the screen and note the difference so the guide can be corrected.

## The limit to know first

Until TikTok audits your app for the Content Posting API, every post is private (`SELF_ONLY`), your
account must be set to private when posting, and at most 5 accounts can post through the app per day.
The chain shows this on the review screen. Public posting needs the audit: apply at
https://developers.tiktok.com/application/content-posting-api once the app works.

## 1. Create the app

1. Sign up at https://developers.tiktok.com and create an app (an individual developer account is fine).
2. Fill in the app details: a 1024x1024 icon, a Terms of Service URL, a Privacy Policy URL and a website.
   TikTok checks these pages, so they must be pages you control (a simple personal site works).
3. Platform: choose **Desktop**. Only a Desktop app may use an `http://localhost` redirect; a Web app must
   use `https`.
4. Add products:
   - **Login Kit**: add the redirect URI `http://localhost:8765/callback`, exactly as written (no trailing
     slash).
   - **Content Posting API**: turn on **Direct Post**.
5. Scopes: `video.publish` and `video.list`.
6. Copy the **Client key** and **Client secret**.

While the app is in review you can use a **Sandbox**: switch the app to Sandbox, create one, and add your
own TikTok account as a target user. A login with an account that is not a target user fails.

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
- TikTok processes a video after upload; the target shows `processing` until TikTok finishes, and `tick`
  checks again.
- TikTok's refresh token changes every time it is used; the chain stores the new one automatically.

## Settings for each video

Set them in your settings file under `[platforms.tiktok.options]`, or for one video with
`--option tiktok.NAME=VALUE` on `add`: `is_aigc` (true when the video is made with AI), `disable_comment`,
`disable_duet`, `disable_stitch` (each true or false) and `video_cover_timestamp_ms` (which millisecond of
the video is the cover).
