# Troubleshooting

Each entry says what you see, why it happens, and what to do. Nothing here asks you to paste a secret
anywhere except the extension's settings form or the `videochain connect` prompt. If someone asks you for a
secret in a chat or an issue, do not send it.

If your problem is not here, [open an issue](https://github.com/moisesvivass/video-chain/issues). Say what
you did and what the screen said. Never include keys, secrets or links to private videos.

- [Installing the extension](#installing-the-extension)
- [Setting up](#setting-up)
- [Connecting an account](#connecting-an-account)
- [Approving](#approving)
- [Publishing](#publishing)
- [After publishing](#after-publishing)
- [Logs](#logs)
- [Remove everything](#remove-everything)

## Installing the extension

### The download link says "Not Found"

**Why.** No release has been published yet, or GitHub is unreachable.
**What to do.** Open the [releases page](https://github.com/moisesvivass/video-chain/releases). If it lists
no release, the extension file is not out yet.

### Double-clicking the file does nothing, or opens the wrong program

**Why.** Your computer does not link `.mcpb` files to Claude Desktop, or Claude Desktop is out of date.
**What to do.** Update Claude Desktop. Then open **Settings > Extensions** (or **Settings > Desktop app >
Manage** next to Extensions) and drag the file onto that page.

### There is no "Extensions" in Settings

**Why.** Either your version shows it under **Settings > Desktop app**, or your organization turned
extensions off. Extensions exist only in the Claude Desktop app on Windows and Mac, not on the website or
the phone app.
**What to do.** Look for **Settings > Desktop app > Manage** next to Extensions. If it is not there and you
use a work account, ask the person who manages Claude for your organization.

### The extension shows "Disabled" or "Not allowed in your current organization"

**Why.** Your organization limits which extensions can be installed.
**What to do.** Ask an Owner of your organization to allow it.

### The Extensions page freezes after installing

**Why.** An older Claude Desktop version had this bug with extensions like this one. People reported it
fixed in a later version.
**What to do.** Update Claude Desktop and install again.

### The extension shows an error or "server disconnected" right after installing

**Why.** The first start downloads Python and the libraries video-chain uses. That needs the internet and a
few minutes. A work network that blocks downloads from GitHub makes it fail.
**What to do.** Check the internet connection, wait a few minutes, then quit Claude completely and open it
again. On a work network, try from home.

## Setting up

### "the timezone ... is not one I know"

**Why.** The timezone in the form is not a name from the timezone list, for example `EST` or `Toronto`.
video-chain uses your computer's own until it is fixed.
**What to do.** Leave the field empty to keep your computer's, or write a name like `America/Toronto`. Save,
quit Claude and open it again.

### I changed a value in the form and nothing changed, or it says a field is empty

**Why.** The form is read when the extension starts.
**What to do.** Save the form, quit Claude completely and open it again.

### Setup says a network is "todo"

**Why.** Its ID or secret is not in the form yet, or the account is not connected yet.
**What to do.** Do what the line says. If it asks for the ID and secret, follow that network's guide:
[YouTube](setup/youtube.md), [Instagram](setup/meta.md), [TikTok](setup/tiktok.md). If it says ready to
connect, ask "connect my YouTube" (or Instagram, or TikTok).

### The extension is empty, but I already used video-chain from the command line

**Why.** The extension and the command line keep their settings in different folders by default.
**What to do.** See [If you already use the command line](setup/desktop-extension.md#if-you-already-use-the-command-line).

## Connecting an account

### "Google hasn't verified this app"

**Why.** The app is your own and Google has not reviewed it. That is expected, and no review is needed for
an app only you use.
**What to do.** Click **Advanced**, then **Go to (your app's name) (unsafe)**. On the next screen tick both
boxes, then **Continue**.

### Google says "Access blocked"

**Why.** Your Google app is still in **Testing**, and the account you chose is not on its list of test users.
Google stops there, so video-chain only sees that no answer came back.
**What to do.** In the Google Cloud console open **Google Auth Platform > Audience** and press **Publish
app**, so the status reads **In production**. Then connect YouTube again.

### "no answer came back from the browser in time"

**Why.** The sign-in was not finished within five minutes, or the network showed an error page of its own.
Those pages never reach video-chain.
**What to do.** Connect again and read what the tab says. "Access blocked" is the entry above. For Meta and
TikTok, look for the message in the entries below.

### It connected another account than the one I wanted

**Why.** The browser was signed in to another account, or the account has more than one channel or Page.
**What to do.** Connect again and choose the right one on the network's screens. video-chain then uses the new
one. A post made for the old account is not sent to the new one: cancel it and add the video again.

### YouTube asks me to sign in again every week

**Why.** Your Google app is still in **Testing**. Google ends a Testing app's sign-in 7 days after you
allow it.
**What to do.** In the Google Cloud console open **Google Auth Platform > Audience** and press **Publish
app**, so the status reads **In production**. Then connect YouTube once more.

### The connection fails right after the Google screens

**Why.** Either one of the two boxes on Google's consent screen was left unticked, or the client secret was
pasted wrong (the message mentions **401**).
**What to do.** Connect again and tick both boxes. For a 401, paste the secret again: in the extension's
form, or on the command line with `uv run videochain connect youtube --new-secret`. If you no longer have
the secret, make a new one: Google Cloud console, **Clients**, your client, **Add secret**.

### Meta says "Invalid Scopes"

**Why.** A permission video-chain asks for is not switched on in your Meta app.
**What to do.** Redo steps 6 and 7 of the [Instagram guide](setup/meta.md#1-create-the-meta-app).

### Meta says "Can't load URL: the domain of this URL isn't included in the app's domains"

**Why.** The Meta app has no Website platform.
**What to do.** Do step 8 of the [Instagram guide](setup/meta.md#1-create-the-meta-app).

### Signed in to Meta, but no Instagram account came back

**Why.** The Instagram account is not a professional account, or it is not linked to the Facebook Page you
chose, or you did not tick it on Meta's screen.
**What to do.** Redo chores 1 and 3 in [step 0 of the Instagram guide](setup/meta.md#0-what-you-need-first).
Connect again and tick both the Page and the Instagram account.

### The TikTok login fails

**Why.** In a Sandbox, only accounts added as target users can log in, and a new target user can take up to
an hour to appear.
**What to do.** Check the account under **Sandbox settings > Target users**. If you just added it, wait and
try again.

### The chat says the tool timed out while I was still signing in

**Why.** Chat apps stop waiting for a tool after a while. video-chain keeps waiting for your sign-in for
five minutes.
**What to do.** Finish the sign-in in the browser tab. Then ask "set up video-chain" to see whether the
account is connected. If it is not, wait five minutes and ask to connect again.

### "port 8765 is in use"

**Why.** An earlier sign-in is still waiting, or another program uses that port.
**What to do.** Wait five minutes for the earlier sign-in to end, then connect again. If it still happens,
restart the computer.

### The browser says "This answer belongs to an earlier attempt"

**Why.** You used a browser tab left over from an earlier try.
**What to do.** Close it. Use only the tab the last connect opened.

### A network stopped working after weeks or months

**Why.** Sign-ins end. Instagram: 90 days after you connect, or when you change your Facebook password.
YouTube: after 6 months without use, or when you remove the app's access. TikTok: after 180 days without
use.
**What to do.** Connect that network again.

### I replaced a client ID or client key

**Why.** A sign-in belongs to the app it was made with. With new keys you need a new sign-in.
**What to do.** Put the new ID and the new secret in the form, save, restart Claude, and connect that network
again.

## Approving

### Nothing appeared in the chat to approve

**Why.** You approve on a page in your browser, not in the chat.
**What to do.** Look at your browser: a tab opened at an address that starts with `http://127.0.0.1`. Check
the post there and press **Post now** or **Not now**. If no tab opened, ask the agent to open the approval
page. From a terminal, `videochain approve TARGET` always works.

### The agent says a sign-in or an upload is "still" going

**Why.** Chat apps stop waiting for a tool after about a minute, and a first sign-in or a large upload can
take longer. video-chain keeps working in the background and answers before the chat app gives up.
**What to do.** Finish the sign-in in your browser, or wait a minute for the upload, then ask the agent to
connect or publish again. It shows the result. It never uploads the same post twice.

### The answer says "Not approved", but I did not refuse

**Why.** This is about cards in the chat, which are off unless you turned them on. A card closes by itself
after a short while, or was accepted without ticking its box. Neither is an approval.
**What to do.** Ask to see the approval again when you are ready. Nothing was approved or published.

### The approval was cancelled

**Why.** Something about the post changed after you approved it: the text, the visibility, the time, the
account or the file. An approval only covers the exact post you saw. An approval also runs out after a week.
**What to do.** Approve the new version.

### The approval page does not load

**Why.** The page is served by video-chain on your own computer. If the agent or the chat app was closed,
the page is gone.
**What to do.** Ask the agent to show the approval again and use the new tab.

## Publishing

### TikTok refuses a public post

**Why.** TikTok only lets an app it has not audited post privately, and a personal app does not pass that audit.
video-chain says so before you approve, instead of letting TikTok refuse it after.
**What to do.** Post it as private. You can change who sees it in the TikTok app; we have not tested that step.

### I dragged the video into the chat and it was not found

**Why.** video-chain reads the file from your disk. A video dropped into the chat does not reach it.
**What to do.** Give the video's full path. Windows: right-click the video, **Copy as path**, paste. Mac:
right-click the video, hold **Option**, **Copy "name" as Pathname**, paste.

### "not a supported video file"

**Why.** video-chain accepts `.mp4`, `.mov`, `.m4v` and `.webm` files.
**What to do.** Export the video from your editor as an MP4.

### YouTube refuses with "a title is required"

**Why.** A YouTube video needs a title, and the draft had none.
**What to do.** Ask the agent to write a title for the YouTube post, then approve again.

### Instagram refuses a private or unlisted post

**Why.** Instagram has no private posts. A Reel is always public.
**What to do.** Add the video for Instagram without a visibility, or leave Instagram out.

### TikTok refuses with "unaudited_client_can_only_post_to_private_accounts"

**Why.** With your own app, TikTok only accepts private posts, on an account that is set to private. video-chain
now checks the account before you approve, so you should only see this if the account went public after that.
**What to do.** In the TikTok app: Settings and privacy > Privacy > **Private account**. Then ask to retry
the post and approve it again. Read the warning in the [TikTok guide](setup/tiktok.md#the-limit-to-know-first)
before you do this on an account with an audience.

### The post says "processing"

**Why.** The network accepted the upload and is still preparing the video.
**What to do.** Ask to publish that post again a minute later. It continues the same upload; it does not
post twice.

### "another videochain run is in progress"

**Why.** An upload is still running, often because the chat stopped waiting while a large video was
uploading.
**What to do.** Wait a few minutes, then ask for the status. Do not add the video again.

### The post is "paused"

**Why.** A daily limit was reached (for example YouTube's 100 uploads a day), or the sign-in ended.
**What to do.** The message says which. For a limit, wait: it continues when you ask to publish again after
the reset. For a sign-in, connect that network again, then ask to publish again.

### A scheduled Instagram or TikTok post did not go out

**Why.** Instagram and TikTok cannot schedule through their APIs. The post waits on your computer.
video-chain sends it at its time if the computer is on and your chat app is open. If more than a day passed, the
approval ran out.
**What to do.** Open the chat app and ask the agent to run `tick`. If it asks for a new approval, approve it
again. On the command line, `uv run videochain tick` does this, and you can have your system run it every few minutes. YouTube
schedules by itself.

### "The file is not there any more, or changed"

**Why.** The video was moved, renamed or exported again after you added it.

**What to do.** Add the video again from where it is now. If it is the same file, your approval still holds. If
you exported it again, it is a new post to approve.

### A post is "uncertain" or "mismatch"

**Why.**
- **uncertain:** something failed at a moment where video-chain cannot tell whether the post went out. It
  will not try again by itself, because that could post the video twice.
- **mismatch:** the post on the network no longer matches what you approved. Someone changed it there.

**What to do.** Ask the agent to run `tick` first: it looks for an interrupted post on the network by itself
and settles most of them.

- If one is still **uncertain**, ask the agent to resolve it. A page opens in your browser. Look on your
  profile on that network, then answer there: "Yes, it is there" (paste the post's link; a private
  TikTok post has none, so leave it empty) or "No, it is not there".
  Answer no only after checking, because video-chain may then post it again.
- For a **mismatch**, ask the agent to accept it. A page opens in your browser. Keep the post if it is fine;
  otherwise edit or delete it on the network yourself.

From the command line, the same steps are `videochain tick`, `videochain resolve TARGET --found LINK` (or
`--not-posted`) and `videochain accept TARGET`.

## After publishing

### My YouTube video is not on my channel

**Why.** It was uploaded as private, which is the default. A private video never shows on the channel page.
**What to do.** Find it in YouTube Studio > Content. To publish publicly next time, say "public on YouTube"
when you ask. You can also change this video's visibility in YouTube Studio.

### My TikTok post is not visible

**Why.** With your own app, TikTok makes every post private. This is TikTok's rule for apps it has not
audited, and video-chain cannot lift it.
**What to do.** Find the post under the lock tab on your profile. You can change who sees a post in the
TikTok app yourself; we have not tested that step.

### TikTok shows "live, not checked"

**Why.** TikTok's API only shows public videos, so video-chain cannot read a private post back to compare it.
**What to do.** Look under the lock tab on your profile to be sure it is there.

### Other people do not see my Reel

**Why.** Not confirmed. Meta's documentation says that what an app in development mode publishes is shown
only to people with a role on the app. We have not checked whether that hides a Reel.
**What to do.** Open the Reel's link in a private browser window, where you are not logged in. If it does
not show, please [tell us](https://github.com/moisesvivass/video-chain/issues).

## Logs

- **What video-chain did with a post:** ask the agent to show that post. Each target keeps its full history.
  On the command line: `uv run videochain show TARGET`.
- **Claude Desktop's own logs for the extension:** on Windows, the folder `%APPDATA%\Claude\logs`; on a
  Mac, `~/Library/Logs/Claude`. The location can differ between versions of Claude Desktop.

video-chain never writes a key, a secret or a token to its history. Still, read a log before you share it.

## Remove everything

1. **Remove the extension:** Claude Desktop, **Settings > Extensions**, remove video-chain.
2. **Delete its folder:** the video-chain folder from the form, by default `video-chain` in your home
   folder. It holds your settings and the list of your posts. It is also the memory that stops a video
   from being uploaded twice, so delete it only when you are done with video-chain.
3. **Delete the stored sign-ins** from your computer's password store. Windows: open **Credential Manager**,
   **Windows Credentials**, and remove the entries named `video-chain`. Mac: open **Keychain Access**, search
   for `video-chain`, and delete the entries.
4. **Remove the app's access on each network:** in your Google account under third-party connections, in
   Facebook under Settings > Business integrations, and in the TikTok app under Settings and privacy >
   Security & permissions > Manage app permissions. Menu names change; look for the list of apps with
   access to your account.
5. Optional: delete the developer apps you created in the Google Cloud console, Meta for Developers and
   TikTok for Developers.

Your posts on the networks stay where they are. Delete them on each network if you want them gone.
