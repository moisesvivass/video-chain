# Instagram

Instagram API with Facebook Login for Business: the Instagram professional account is linked to a Facebook Page, and the app logs in through Facebook. This is the setup the adapter uses (`src/videochain/platforms/instagram.py`, shared pieces in `platforms/meta.py`; [decision 0003](../decisions/0003-instagram-facebook-login.md)). Researched Dec 2026 from developers.facebook.com only. Graph version in the docs and in the code: `v27.0`. "UNVERIFIED" means it could not be confirmed in official docs.

**Proven on Dec 9 2026 with this chain:** a test Page and a test Instagram professional account, a Meta app in development mode, connected over `http://localhost:8765/callback`; a Reel was uploaded from a local file through `rupload`, published, and read back.

**Which setup, and why this one.** Meta lists three setups:

| Setup | Meta describes it as | Facebook Page | Local file upload (`rupload`) | Host |
|---|---|---|---|---|
| Instagram API with Unified Login | "recommended for new integrations" | Not needed (needs a business portfolio) | Yes | `graph.facebook.com` |
| Instagram API with Instagram Login | for existing Instagram Login integrations | Not needed | **No**: `video_url` only, which must be a public URL | `graph.instagram.com` |
| Instagram API with Facebook Login | for existing Page-linked integrations | **Required** | Yes | `graph.facebook.com` |

The chain publishes a file that sits on the person's computer, so it needs the resumable upload. `upload_type=resumable` is "Only for apps that have implemented Facebook Login for Business". Instagram Login would force the chain to host the video at a public URL first. Unified Login also supports `rupload`; moving to it is parked in the roadmap. An app can hold only one setup of the Instagram use case.
Sources: https://developers.facebook.com/documentation/instagram-platform/overview · https://developers.facebook.com/documentation/instagram-platform/content-publishing.md · https://developers.facebook.com/documentation/development/create-an-app/instagram-use-case.md

## Developer setup (step by step, for a semi-technical person)
1. The Instagram account must be **professional** (Business or Creator) and **connected to a Facebook Page**. The Facebook user must be able to perform tasks on that Page.
2. Register as a Meta developer, then create an app with two use cases: **Manage everything on your Page** and **Manage messaging and content on Instagram**.
3. In the Page use case, add `pages_manage_posts` and `pages_read_engagement`.
4. In the Instagram use case, choose **API setup with Facebook login** and press **Add all required permissions** (Meta's guide name; the dashboard showed "Add required content permissions" on Dec 9 2026). Meta's guide lists the defaults for content management as `business_management`, `instagram_basic`, the content publishing permission, `pages_read_engagement` and `pages_show_list`.
5. Add a **Website** platform with Site URL `http://localhost:8765/` under App settings > Basic. Confirmed live on Dec 9 2026: in development mode Meta then accepts the `http://localhost:8765/callback` redirect without registering it. A Live app is **UNVERIFIED** (it may require `https`).
6. **Access levels:** Standard Access is the default, for people with a role on the app. Advanced Access is "required if your app serves Instagram professional accounts that you don't own or manage" and needs App Review plus Business Verification. **Publishing to your own account needs no App Review.**
7. **App mode:** the app stays in development mode. Meta says that what a development-mode app publishes is shown only to people with a role on the app. Whether that hides a Reel from other people is **UNVERIFIED** (not checked on the Dec 9 2026 test Reel).

The click-by-click version is [docs/setup/meta.md](../setup/meta.md).
Sources: https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/get-started · https://developers.facebook.com/documentation/development/create-an-app/instagram-use-case.md · https://developers.facebook.com/docs/development/register · https://developers.facebook.com/docs/instagram-platform/overview · https://developers.facebook.com/docs/instagram-platform/app-review

## Auth
One Facebook login serves Instagram and the Facebook Page (`meta.OAUTH`). The details of the dialog and the token exchange are in [facebook.md](facebook.md#auth).

- **Dialog:** `https://www.facebook.com/v27.0/dialog/oauth` with `client_id`, `redirect_uri`, `state`, `response_type=code`, `scope` (comma-separated) and `auth_type=rerequest`, which asks again for a permission the person declined before.
- **Scopes the chain asks for:**

| Scope | Why |
|---|---|
| `pages_show_list` | Find the Page and its token (`GET /me/accounts`) |
| `pages_read_engagement` | Read the Page's videos back |
| `pages_manage_posts` | Publish Reels to the Page |
| `instagram_basic` | Read the linked Instagram account and its media |
| `instagram_content_publish` | Publish Instagram Reels |
| `business_management` | Added by Meta to every Page app; needed for Pages held in a business portfolio |

- **PKCE:** not used. It is not documented for the manual flow (**UNVERIFIED**); the code exchange uses the app secret.
- **Code to token:** `GET https://graph.facebook.com/v27.0/oauth/access_token` with `client_id`, `redirect_uri`, `client_secret`, `code`. Returns a short-lived user token.
- **Long-lived user token:** the same endpoint with `grant_type=fb_exchange_token`. About 60 days.
- **Page token and Instagram id:** `GET /me/accounts?fields=id,name,access_token,instagram_business_account`. Each Page comes back with its own `access_token` and, when an Instagram professional account is linked, `instagram_business_account.id`. The chain stores the Page token under that Instagram id, and uses it for every Instagram call. A Page with no linked Instagram account has no `instagram_business_account`: that is the "no Instagram account came back" case.
- **What was granted:** `GET /me/permissions`. The login dialog lets the person untick any permission.
- **Lifetime:** a Page token obtained from a long-lived user token has no expiration date. It is invalidated by a password change, a lost Page role or revoked permissions. Meta's access to the person's data lapses 90 days after they connect, and they connect again.
- **Revocation:** `DELETE /{user-id}/permissions` de-authorizes the app.
- **Redirect URI:** `http://localhost:8765/callback`; see step 5 above.

Sources: https://developers.facebook.com/docs/facebook-login/guides/advanced/manual-flow · https://developers.facebook.com/docs/facebook-login/guides/access-tokens/get-long-lived · https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/get-started

## Publish a Reel
Host `https://graph.facebook.com/v27.0`. Token: the linked Page's access token, sent as `Authorization: Bearer`. `{ig-user-id}` is the Page's `instagram_business_account.id`.

0. **Check the quota first:** `GET /{ig-user-id}/content_publishing_limit?fields=quota_usage,config`. A full quota is a limit, raised before anything exists.
1. **Create a resumable container:** `POST /{ig-user-id}/media`
   - Sent by the chain: `media_type=REELS`, `upload_type=resumable`, `caption`.
   - Optional, from the target's options: `share_to_feed` (true means Feed and Reels tabs, false means Reels tab only), `thumb_offset` (ms, default 0), `is_ai_generated=true`, `is_paid_partnership=true`.
   - `is_paid_partnership` (added Apr 22 2026, "Available for Instagram API with Facebook Login only") turns on the "Paid partnership" label without naming a brand. Whether Instagram accepts it on a Reel from an account not set up for branded content is **UNVERIFIED** (not tried live yet). Sources: https://developers.facebook.com/documentation/instagram-platform/changelog/ · https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/media
   - Other optional fields the API accepts and the chain does not send: `cover_url` (public JPEG; overrides `thumb_offset`), `audio_name`, `collaborators` (≤3 usernames), `location_id`, `user_tags`, `trial_params`, `branded_content_sponsor_ids` (≤2 Instagram user ids of the brands; sets `is_paid_partnership`; ids come from the Business Discovery API).
   - Returns `{"id":"<IG_CONTAINER_ID>"}`. The chain saves it in the checkpoint at once (`phase: created`).
2. **Upload the file:** `POST https://rupload.facebook.com/ig-api-upload/v27.0/<IG_CONTAINER_ID>`
   - Headers: `Authorization: OAuth <TOKEN>`, `offset: 0`, `file_size: <bytes>`, with the binary as the body.
   - For a hosted file the API also accepts a `file_url: <url>` header in place of the body. The chain does not use it.
   - Whether `ig-api-upload` resumes at an offset is **UNVERIFIED**; a resumed upload starts again from 0. The upload creates nothing, so sending it again changes nothing durable. Checkpoint `phase: uploaded`.
3. **Poll:** `GET /{container-id}?fields=status_code,status`
   - `status_code` values: `IN_PROGRESS`, `FINISHED` (ready), `ERROR`, `EXPIRED` (not published within 24 h), `PUBLISHED`.
   - On `ERROR`, `status` holds an error subcode.
   - Meta recommends polling "once per minute, for no more than 5 minutes".
   - Container field `copyright_check_status` {`status`, `matches_found`} is also available.
4. **Publish:** `POST /{ig-user-id}/media_publish` with `creation_id=<IG_CONTAINER_ID>` returns `{"id":"<IG_MEDIA_ID>"}`. This call runs once and is never retried: a timeout on it is uncertain. The chain saves the media id right after (`phase: published`).
   - Since Oct 5 2026 the answer may also carry `config_issue`: `CAPTION_NOT_ATTACHED` (live without its caption) or `USER_TAGGING_FAILURE` (live without its user tags). The reference calls it "A part of the request that was dropped even though the media published" and asks to treat it as "a signal to reconcile rather than as an error". The chain keeps the post live, saves the code in the checkpoint, and marks the target `mismatch` at once with what to do in the app. Sources: https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/media_publish · https://developers.facebook.com/documentation/instagram-platform/changelog/

A Reel is always public: the API has no visibility field.

Sources: https://developers.facebook.com/documentation/instagram-platform/content-publishing.md · https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media · https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-container

## Scheduling
**Not supported.** The API has no scheduled-publish parameter. The docs only tell apps that "schedule posts to be published in the future" to enforce the rate limit themselves. To schedule, store the job and run create, poll and publish at the target time. Containers expire after 24 h, so create them close to publish time.
Source: https://developers.facebook.com/documentation/instagram-platform/content-publishing.md

## Read-back
The chain reads `GET /{ig-media-id}?fields=id,caption,permalink,timestamp,media_type` and compares the caption with what was approved. Visibility is always public.

Other fields the API offers: `media_product_type`, `media_url`, `thumbnail_url`, `shortcode`, `username`, `like_count`, `comments_count`, `is_shared_to_feed`, `media_audio_type`, `copyright_check_information`.
- `media_type` is `VIDEO` for a published Reel (`CAROUSEL_ALBUM`/`IMAGE`/`VIDEO`). `media_product_type`=`REELS` (values `AD`, `FEED`, `STORY`, `REELS`) identifies a Reel.
- The IG Media reference marks `caption` and `media_product_type` as "Available for Instagram API with Facebook Login only", which is the setup the chain uses.
- `timestamp`: ISO 8601 UTC.
- `thumbnail_url`: VIDEO only.

Source: https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media.md

## List and download own media (back catalog)
- `GET /{ig-user-id}/media?fields=...&limit=` returns a maximum of "10K of the most recently created media". Stories are excluded (use `/{ig-user-id}/stories`).
- **Pagination:** `paging.cursors.before/after`. The reference page also documents time-based `since`/`until` (Unix timestamps). The chain follows `paging.cursors.after` and never `paging.next`, whose URL carries the token. Standard cursor paging on this edge is **UNVERIFIED**.
- The chain keeps the items whose `media_type` is `VIDEO`, and downloads a Reel from its `media_url` (a CDN link: no token goes with it).
- **`media_url` omitted** (changelog Jul 30 2026; still HTTP 200):
  - "The video contains copyrighted or licensed audio, including audio added from the Instagram audio library, or it has been flagged for a copyright violation." This applies to all video media "even when the app user owns the media".
  - A Reel whose owner turned off downloads: applies "only on endpoints that read other users' media … Reading your own media through `GET /<IG_USER_ID>/media` or `GET /<IG_MEDIA_ID>` is not affected".
  - Image media and carousel containers are not affected, but carousel video children can be.
  - Meta's advice: "Treat `media_url` as an optional field in your app and fall back to `permalink` or `thumbnail_url` when it is absent."
- **`copyright_check_information`:** has `status` (`completed`/`error`/`in_progress`/`not_started`) and `matches_found`. When violating, it returns `copyright_matches[]` with mitigation actions (`BLOCK`/`MUTE`).
- **Resolution of the `media_url` video:** not documented (**UNVERIFIED**). The download URL is a CDN link. Download promptly; expiry is **UNVERIFIED**.

Sources: https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media.md · https://developers.facebook.com/documentation/instagram-platform/changelog/

## Limits
- **Publishing:** the content-publishing guide says "100 API-published posts within a 24-hour moving period", enforced on `media_publish`. The same page, the `media_publish` reference and the `content_publishing_limit` sample all say **50**. **Read the live value instead of hardcoding it** (the chain does, before each post): `GET /{ig-user-id}/content_publishing_limit?fields=quota_usage,config&since=<unix ≤24h ago>` returns `{"data":[{"quota_usage":2,"config":{"quota_total":50,"quota_duration":86400}}]}`.
- **Reel video specs:**
  - Container and codecs: MOV or MP4 (no edit lists, moov atom at front). HEVC or H.264, progressive, closed GOP, 4:2:0. 23–60 fps.
  - Size, aspect and bitrate: max 1920 px wide. Aspect 0.01:1–10:1 (9:16 recommended). VBR ≤25 Mbps.
  - Audio: AAC ≤48 kHz, 1–2 ch, 128 kbps.
  - Duration and file size: **3 s–15 min**, **≤300 MB**.
  - Cover: JPEG ≤8 MB, sRGB, 9:16.
- **Caption:** max 2,200 characters, 30 hashtags, 20 @ tags.
- **API rate limit:** Business Use Case limit, "Calls within 24 hours = 4800 * Number of Impressions".
- **Other:** container expires after 24 h. Filters and shopping tags are not supported.

Sources: https://developers.facebook.com/documentation/instagram-platform/content-publishing.md · https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/content_publishing_limit · https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media · https://developers.facebook.com/docs/instagram-platform/overview

## Errors
Format: code/subcode, meaning, then class.

**Transient (retry, max 2–3 times with backoff):**
- -1/2207001: server error.
- -1/2207032: create media failed. Re-create the container.
- -1/2207053: unknown upload error. Use a new container.
- -2/2207003: download timeout.
- 24/2207008: container not found or expired. Retry 1–2 times within 30 s–2 min, then use a new container.
- 9007/2207027: not ready. Poll until `FINISHED`, then publish.
- Graph codes 1 and 2.

**Limit (wait):**
- 9/2207042: daily publishing limit reached. Retry the next day.
- Graph 4, 17, 341: throttling.
- Graph 368: temporary policy block.

**Auth (reconnect):**
- Graph 190: token expired or invalid.
- Graph 102, subcodes 463 and 467: expired or invalid session or token.
- Graph 10 and 200–299: missing permission.
- 24/2207006: media not found. Possible missing permission or expired token.
- 25/2207050: account restricted or checkpointed. The user must fix it in the Instagram app.

**Invalid (fail, do not retry as-is):**
- 352/2207026: unsupported video format.
- 1/2207057: `thumb_offset` out of bounds.
- 100/2207023: unknown media type.
- 100/2207040: more than 20 @ tags.
- 36004/2207010: caption too long.
- 9004/2207052: `video_url` not fetchable. Only for a hosted file, which the chain does not use.
- -2/2207020: container expired. Create a new one.
- Graph 506: duplicate post.

**Uncertain:**
- 4/2207051: "We restrict certain activity…" (treated as spam). Do not auto-retry; surface it to the user.
- A `media_publish` timeout or 5xx: the post may have gone live. Before retrying, check container `status_code` (`PUBLISHED`?) or list recent media.
- Container `ERROR` with an unlisted `status` subcode.

Code 80002 is Instagram's own throttle: a limit, so the target pauses.

Codes 32 and 613 are not listed on the Graph error page (**UNVERIFIED**; treat as limit).

Sources: https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/error-codes · https://developers.facebook.com/docs/graph-api/guides/error-handling

## The account's name

`GET /{ig-user-id}?fields=name,username` gives the account's name and handle. Confirmed on a real test account on Dec 11 2026. The review screen and `connect` use it, so
the person sees the account and not an id.
