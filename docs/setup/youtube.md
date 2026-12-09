# Connect YouTube

You need the Google account that owns the channel. Time: about 20 minutes. Background facts:
[docs/platforms/youtube.md](../platforms/youtube.md).

## 1. Create the Google Cloud project and turn on the API

1. Go to https://console.cloud.google.com/ and sign in with the channel's Google account.
2. Create a project (project picker, **New project**). Any name, for example `video-chain`.
3. In **APIs & Services > Library**, find **YouTube Data API v3** and click **Enable**.

## 2. Consent screen

1. Open **Google Auth Platform** (APIs & Services > OAuth consent screen). Choose **External**.
2. App name, support email, developer email: yours.
3. **Audience > Test users > Add users**: add the channel owner's email. Save.

4. **Audience > Publish app**, so the status reads **In production**.

Do not leave the app in **Testing**: there, Google ends the connection 7 days after you allow it, and every
scheduled upload after that fails. An app in production with your own account needs no review: Google shows a
warning that the app is unverified, which you accept because it is your own app. (If the channel belongs to a
Google Workspace organization, you can choose **Internal** instead of External; it has no 7-day limit either.)

## 3. The client

1. **Clients > Create client**, type **Desktop app**, any name, **Create**.
2. Copy the **Client ID** and the **Client secret**. Desktop apps need no redirect URI: the chain uses
   `http://localhost:8765/callback`, which Google allows for desktop clients.

## 4. Tell the chain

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
choose the channel's account, accept the warning that the app is unverified (it is your own app), allow
access. The terminal says `Connected youtube account my-channel`.

`uv run videochain doctor` should show `ok youtube`.

A **401** right after the browser step almost always means the client secret was pasted wrong (the input is
hidden, so nothing shows). Run `uv run videochain connect youtube --new-secret` and paste it again.

## 5. A first private upload

```
uv run videochain add VIDEO.mp4 --to youtube --visibility private
uv run videochain draft 1
uv run videochain approve 1     # type the code it shows to approve exactly what you read
uv run videochain publish 1     # uploads; YouTube then processes the video
uv run videochain publish 1     # a minute later: continues it, reads it back, marks it verified
```
`videochain tick` does the same for every target that is due.
The video is in YouTube Studio > Content (a private video never shows on the public channel page).

## Good to know

- Uploads cost quota: the default project allows about 100 uploads a day. When it runs out, targets pause
  until midnight Pacific time and continue on their own.
- A scheduled video is uploaded as private with a publish time; YouTube makes it public at that time. Set
  the target's visibility to `public` for a scheduled video.
- Unless you say otherwise, every upload declares the video as not made for kids and as not containing
  realistic AI-generated content. If either is true, say so when you add the video, for example
  `--option youtube.synthetic_media=true` or `--option youtube.made_for_kids=true`. To make it the default
  for every video, put it in your settings file:

  ```toml
  [platforms.youtube.options]
  synthetic_media = true
  ```

  The options YouTube reads are `made_for_kids`, `synthetic_media`, `paid_placement`, `notify_subscribers`
  and `category_id`. A misspelled name is refused on the review screen instead of being ignored.
