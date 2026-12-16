# Connect Instagram and Facebook

One Meta app and one connection cover both. Time: about 30 minutes for the app, plus the account chores in
step 0 if your Instagram is a personal account. Background facts:
[docs/platforms/instagram.md](../platforms/instagram.md), [docs/platforms/facebook.md](../platforms/facebook.md),
and why it works this way: [decision 0003](../decisions/0003-instagram-facebook-login.md).

**What you get.** video-chain publishes your video as an Instagram Reel. A Reel is public at once: Instagram
has no private posts. From the command line it can also publish a Reel to your Facebook Page.

The Instagram part of this guide was followed from start to finish on Dec 9 2026 with a test Page and a
test Instagram account, and a Reel was published and verified. Facebook Reels have not been published live
yet. Meta changes these screens often: if one looks different, trust the screen and
[tell us](https://github.com/moisesvivass/video-chain/issues) so the guide can be corrected.

## 0. What you need first

Instagram only lets an app upload a video file for an account that is a professional account and is linked
to a Facebook Page. You need the Page even if you never post on it. Do these three chores once:

1. **Make your Instagram account a professional account** (Business or Creator). It is free. In the
   Instagram app: your profile, the menu (three lines), **Account type and tools**, **Switch to professional
   account**, and follow the screens.
2. **Create a Facebook Page**, if you have none. On a computer: log in to Facebook, click **Pages** on the
   left, then **Create page**. Choose **Public page**, give it a name and a category, and press
   **Create Page**. You can skip the optional steps that follow.
3. **Link the Instagram account to the Page.** On a computer: switch to the Page (your profile photo at the
   top right, then the Page), open **Settings & privacy > Settings**, and under **Permissions** click
   **Linked accounts**. Choose **Instagram**, press **Connect account**, and log in to Instagram.

Then register as a Meta developer, also once: go to https://developers.facebook.com while logged in to
Facebook, click **Get Started**, accept the terms, and verify your account with the code Meta sends to your
phone and email.

From the command line you can use only Facebook (skip chores 1 and 3) or both.

## 1. Create the Meta app

1. Go to https://developers.facebook.com, **My Apps > Create App**.
2. **App details:** a name (for example `yourname-video-chain`) and a contact email.
3. **Use cases:** filter by **Content management** and tick two: **Manage everything on your Page** and
   **Manage messaging and content on Instagram**. Tick both even if you only post to Instagram:
   video-chain asks for the Page permissions too, because the upload goes through your Page.
4. **Business:** "I don't want to connect a business portfolio yet" is fine for your own accounts.
5. Check the summary and finish creating the app. Meta may ask for your Facebook password.

Each use case starts with its permissions switched off. Switch on the ones video-chain asks for, or the
login page answers "Invalid Scopes". You find each use case on the app's **Dashboard** or under **Use
cases**, with a **Customize** button or link.

6. **Manage everything on your Page > Customize:** press **Add** on `pages_manage_posts` and on
   `pages_read_engagement` (Meta asks to add the second to the Instagram use case too: accept).
7. **Manage messaging and content on Instagram > Customize**, tab **API setup with Facebook login:** press
   the button that adds the content permissions. Meta's guide calls it **Add all required permissions**; on
   Dec 9 2026 the screen showed **Add required content permissions**. Do not choose the tab **API setup with
   Instagram login**: video-chain does not use it, and Meta allows one setup per app.

Meta offers three ways to set up Instagram. It recommends Unified Login for new apps and lists the Facebook
login setup for apps linked to a Page. video-chain uses the Facebook login setup because it is the one that
accepts a video file from your computer (see [decision 0003](../decisions/0003-instagram-facebook-login.md)).

Then tell Meta that your own computer may receive the login answer:

8. **App settings > Basic > Add platform > Website**, Site URL `http://localhost:8765/`, then **Save
   changes**. Without it the login ends on "Can't load URL: the domain of this URL isn't included in the
   app's domains". Leave **App domains** empty: Meta refuses `localhost` there. Nothing needs to go under
   Facebook Login for Business > Valid OAuth Redirect URIs either: in development mode Meta allows
   `http://localhost` redirects by itself, and says so if you try to add one.
9. On the same page, note the **App ID**. The **App secret** appears with **Show**. Copy it alone, and only
   at the moment you paste it: into the extension's settings, or into the command line when it asks.
   Do not save it in a document or send it to anyone.

> **Using the desktop extension? Stop here.** Paste the two values into the Instagram boxes of the setup page
> (ask in the chat: "Set up video-chain") and press **Connect Instagram**. Or paste them into **Settings >
> Extensions > video-chain**, save, quit and reopen Claude, then ask: "connect my Instagram". In the browser tab, log in to Facebook, choose your
> Page and its Instagram account, and allow everything it asks for. Read [Good to know](#good-to-know)
> below, then go back to
> [the extension guide](desktop-extension.md#2-connect-your-networks-on-the-setup-page). Step 2 on this
> page is for the command line.

Your own app in development mode works with your own Page and Instagram account; no App Review is needed
for that. Two things come with development mode:

- **Who sees the posts.** Meta's documentation says that while the app is in development mode, what it
  publishes is shown only to people with a role on the app. Going Live needs App Review for
  `pages_manage_posts` and `instagram_content_publish`. Whether this hides a Reel from other people has
  **not been checked yet**. After your first Reel, check it yourself: open the Reel's link in a private
  browser window, where you are not logged in. If it does not show there, other people do not see it.
- **The redirect.** A Live app may require `https` for every redirect. This is UNVERIFIED: the test app is
  still in development mode.

## 2. Tell the chain, and connect once (command line)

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

## Good to know

- **Instagram has only public posts.** A video added for Instagram is public there by default, and asking
  for private or unlisted is refused when you add it. On YouTube the same video stays private.
- **"No Instagram account came back".** If the connection signs in but finds no Instagram account, the
  account is not a professional account, or it is not linked to the Page you chose. Redo chores 1 and 3 in
  step 0, then connect again and tick the Page and the Instagram account on Meta's screen.
- **Connect again every 90 days.** The Page token itself does not expire, but Meta's access to your data
  does: 90 days after you connect, calls start failing until you connect again. In the chat, ask "connect my
  Instagram". On the command line, run `videochain connect facebook`. Changing your Facebook password or
  removing the app also ends it.
- Instagram cannot schedule through the API: the post waits on your computer and goes out when you publish
  it again after its time (or when `tick` runs, on the command line).
- Instagram allows a limited number of API posts per day; when it is reached, targets pause until it resets.
- Facebook Reels: 3 to 90 seconds, vertical. Facebook schedules natively from 10 minutes to 29 days ahead.
- A Page held in a business portfolio needs the `business_management` permission, which the chain asks for.

## Settings for each video

Set them in your settings file under `[platforms.instagram.options]` or `[platforms.facebook.options]`, or
for one video with `--option instagram.NAME=VALUE` on `add`. In the chat, tell the agent.

- Instagram: `share_to_feed` (true or false), `is_ai_generated` (true when the video is made with AI),
  `is_paid_partnership` (true when a brand pays for it: Instagram shows "Paid partnership") and `thumb_offset`
  (which millisecond of the video is the cover).
- Facebook: `is_ai_generated`. Facebook's Reels API has no paid partnership label: mark it in the Facebook app.
