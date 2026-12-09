# Connect Instagram and Facebook

One Meta app and one connection cover both. Time: about 30 minutes. Background facts:
[docs/platforms/instagram.md](../platforms/instagram.md), [docs/platforms/facebook.md](../platforms/facebook.md),
and why it works this way: [decision 0003](../decisions/0003-instagram-facebook-login.md).

This guide follows Meta's official documentation, but it has not been run with a real account yet. If a
screen looks different, trust the screen and note the difference so the guide can be corrected.

## 0. What you need first

- A Facebook Page you manage.
- An Instagram professional account (Business or Creator) linked to that Page: in the Instagram app,
  Settings > Account type and tools; then link it from the Page's settings (Linked accounts).

You can use only Facebook (skip the Instagram link) or both.

## 1. Create the Meta app

1. Go to https://developers.facebook.com, **My Apps > Create App**.
2. Use case: **Manage everything on your Page**. Add Instagram publishing when asked for more use cases
   (Instagram API with Facebook Login).
3. In the app's **Facebook Login for Business** settings, add the redirect URI
   `http://localhost:8765/callback` under **Valid OAuth Redirect URIs**.
4. In **App settings > Basic**, copy the **App ID** and the **App secret**.

Your own app in development mode works with your own Page and Instagram account; no App Review is needed
for that. Two things come with development mode:

- **Who sees the posts.** While the app is in development mode, Meta shows what it publishes only to people
  with a role on the app. To make the posts public, the app must go Live, which needs App Review for
  `pages_manage_posts` and `instagram_content_publish`.
- **The redirect.** Meta allows an `http://localhost` redirect while the app is in development mode; a Live
  app may require `https` for every redirect. This is UNVERIFIED for this chain: a first real run should
  confirm it, and the error appears in the browser if Meta refuses. Note the result in
  `docs/platforms/facebook.md`.

## 2. Tell the chain, and connect once

In your settings file (the same App ID in both):
```toml
[platforms.facebook]
enabled = true
account = "pending"
client_id = "YOUR_APP_ID"

[platforms.instagram]
enabled = true
account = "pending"
client_id = "YOUR_APP_ID"
```
Then:
```
uv run videochain connect facebook
```
Paste the App secret when asked. A browser opens: log in, choose the Page (and its Instagram account),
allow everything requested. The terminal lists what was connected:
```
Connected facebook account 1234567890 My Page
Connected instagram account 17841400000000000 linked to My Page
```
Put those ids in the settings file in place of `"pending"`: the Page id under `[platforms.facebook]`,
the Instagram id under `[platforms.instagram]`. `uv run videochain doctor` should show both `ok`.

## Good to know

- Facebook Reels: 3 to 90 seconds, vertical. Facebook schedules natively from 10 minutes to 29 days ahead.
- Instagram cannot schedule through the API: the chain waits and publishes at the time (`tick`).
- Instagram allows a limited number of API posts per day; when it is reached, targets pause until it resets.
- The Page token itself does not expire, but Meta's access to your data does: 90 days after you connect,
  calls start failing until you connect again. Run `videochain connect facebook` before that date. Changing
  your Facebook password or removing the app also ends it.
- A Page held in a business portfolio needs the `business_management` permission, which the chain asks for.

## Settings for each video

Set them in your settings file under `[platforms.instagram.options]` or `[platforms.facebook.options]`, or
for one video with `--option instagram.NAME=VALUE` on `add`.

- Instagram: `share_to_feed` (true or false), `is_ai_generated` (true when the video is made with AI) and
  `thumb_offset` (which millisecond of the video is the cover).
- Facebook: `is_ai_generated`.
