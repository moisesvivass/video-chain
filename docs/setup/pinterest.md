# Connect Pinterest

Time: about 15 minutes, plus Pinterest's approval of Trial access (an email, can take days). Background
facts: [docs/platforms/pinterest.md](../platforms/pinterest.md).

This guide follows Pinterest's official documentation, but it has not been run with a real account yet. If a
screen looks different, trust the screen and note the difference so the guide can be corrected.

## The limit to know first

With **Trial** access, everything your app creates is a Sandbox entity, visible only to you, and
Pinterest's Sandbox cannot create video Pins. So a video Pin needs **Standard** access, which you request
from the app page after Trial works, with a recorded demo of your app's sign-in flow. Until then the chain
can connect and read your boards, but not publish a video.

## 1. Create the app

1. Have a Pinterest business account (free conversion in Pinterest settings).
2. Go to https://developers.pinterest.com/apps/, accept the terms, **Connect app**, fill in the form. The
   name cannot contain "Pinterest".
3. When the approval email arrives, open the app: **Manage > Configure > Redirect URIs**, add
   `http://localhost:8765/callback`.
4. Copy the **App ID** and the **App secret key**.

## 2. Tell the chain

```toml
[platforms.pinterest]
enabled = true
account = "my-pinterest"        # any label you like
client_id = "YOUR_APP_ID"
```
```
uv run videochain connect pinterest
```
Paste the app secret when asked, log in, allow access. `uv run videochain doctor` should show
`ok pinterest`.

## Every Pin needs a board

Pinterest posts every Pin into a board, so each Pinterest target needs the board's id. Put it once in your
settings file, and every Pin goes there:

```toml
[platforms.pinterest.options]
board_id = "1234567890"
```

For a single video, `--option pinterest.board_id=...` on `add` chooses another board. The chain does not
yet show your boards and their ids; that is parked in the [roadmap](../roadmap.md).

The other settings are `cover_image_url` (an image for the cover), `cover_key_frame_s` (which second of the
video is the cover, when there is no image) and `link` (where the Pin leads).

## Good to know

- Pinterest cannot schedule through the API: the chain waits and publishes at the time (`tick`).
- Videos: 4 seconds to 5 minutes; vertical 9:16 recommended.
- Access tokens last 30 days and refresh automatically; after 60 days without use, connect again.
