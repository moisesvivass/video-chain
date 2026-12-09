# Connect Instagram and Facebook

One Meta app and one connection cover both. Time: about 30 minutes. Background facts:
[docs/platforms/instagram.md](../platforms/instagram.md), [docs/platforms/facebook.md](../platforms/facebook.md),
and why it works this way: [decision 0003](../decisions/0003-instagram-facebook-login.md).

The Instagram part of this guide was followed from start to finish on Dec 9 2026 with a test Page and a
test Instagram account, and a Reel was published and verified. Facebook Reels have not been published live
yet. Meta changes these screens often: if one looks different, trust the screen and note the difference
so the guide can be corrected.

## 0. What you need first

- A Facebook Page you manage.
- An Instagram professional account (Business or Creator) linked to that Page: in the Instagram app,
  Settings > Account type and tools; then link it from the Page's settings (Linked accounts).

You can use only Facebook (skip the Instagram link) or both.

## 1. Create the Meta app

1. Go to https://developers.facebook.com, **My Apps > Create App**.
2. **App details:** a name (for example `yourname-video-chain`) and a contact email.
3. **Use cases:** filter by **Content management** and tick two: **Manage everything on your Page** and
   **Manage messages and content on Instagram**.
4. **Business:** "I don't want to connect a business portfolio yet" is fine for your own accounts.
5. Check the summary and press **Create app**. Meta may ask for your Facebook password.

Each use case starts with its permissions switched off. Switch on the ones the chain asks for, or the
login page answers "Invalid Scopes":

6. **Use cases > Manage everything on your Page > Customize:** press **Add** on `pages_manage_posts` and on
   `pages_read_engagement` (Meta asks to add the second to the Instagram use case too: accept).
7. **Use cases > Manage messages and content on Instagram > Customize**, tab **API setup with Facebook
   login:** press **Add required content permissions**. Meta now calls this setup "legacy" and recommends
   Unified Login; it still works, and the chain uses it (see [decision 0003](../decisions/0003-instagram-facebook-login.md)).

Then tell Meta that your own computer may receive the login answer:

8. **App settings > Basic > Add platform > Website**, Site URL `http://localhost:8765/`, then **Save
   changes**. Without it the login ends on "Can't load URL: the domain of this URL isn't included in the
   app's domains". Leave **App domains** empty: Meta refuses `localhost` there. Nothing needs to go under
   Facebook Login for Business > Valid OAuth Redirect URIs either: in development mode Meta allows
   `http://localhost` redirects by itself, and says so if you try to add one.
9. On the same page, note the **App ID**. The **App secret** appears with **Show**: copy it alone, and only
   when the chain asks for it.

Your own app in development mode works with your own Page and Instagram account; no App Review is needed
for that. Two things come with development mode:

- **Who sees the posts.** Meta's documentation says that while the app is in development mode, what it
  publishes is shown only to people with a role on the app. Going Live needs App Review for
  `pages_manage_posts` and `instagram_content_publish`. Whether this applies to the test Reel above has not
  been checked yet.
- **The redirect.** A Live app may require `https` for every redirect. This is UNVERIFIED: the test app is
  still in development mode.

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

If you close the terminal before reading those lines, connect again: Meta remembers what you allowed, so
the second time is two clicks. Use only the browser tab the last `connect` opened. A tab left over from an
earlier try is answered "This answer belongs to an earlier attempt", and the terminal keeps waiting.

Instagram has only public posts. A video added with `--to instagram` is public there by default, and asking
for private or unlisted is refused when you add it. On YouTube the same video stays private.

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
