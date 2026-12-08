# Instagram

Instagram API with Instagram Login (Business Login for Instagram), with no Facebook Page. Researched Dec 2026 from developers.facebook.com only. Latest Graph version seen in the docs: `v27.0`.

**Which setup to use:** Meta now lists three setups. The **Instagram API with Unified Login** is "recommended for new integrations". It needs no Facebook Page, but it does need a business portfolio. It runs on `graph.facebook.com` with a Business Integration System User token through Facebook Login for Business. It also supports `rupload` resumable uploads. Instagram Login (`graph.instagram.com`, `instagram_business_*` scopes) is described as the option for existing Instagram Login integrations. This doc covers Instagram Login, as asked. If the adapter needs local-file upload, consider Unified Login (see Publish).
Source: https://developers.facebook.com/documentation/instagram-platform/overview

## Developer setup (step by step, for a semi-technical person)
1. Instagram account must be **professional** (Business or Creator; `account_type` = `Business` / `Media_Creator`). The tester account "must be public".
2. Create a Meta developer account, then go to App Dashboard → **Create App**. Use case: **Other**. App type: **Business** (this is required to add Instagram).
3. Add the **Instagram** product and click **Set up**. "API setup with Instagram login" is added automatically.
4. In **Generate access tokens**, click **Add account** and log into your IG account. Manage testers under **App Roles → Roles** or **Instagram → API setup with Instagram login**. **Generate token** gives a 60-day long-lived token directly (good for a single-owner tool).
5. Go to **Set up Instagram business login → Business login settings**. Add the OAuth redirect URIs, a Deauthorize callback URL and a Data deletion request URL.
6. **Access levels:** Standard Access is the default, for people with roles on the app. Advanced Access is "required if your app serves Instagram professional accounts that you don't own or manage". It needs App Review plus Business Verification. For an app "only for a business I own or manage" with Standard Access, App Review is "Not required". **Publishing to your own account therefore needs no App Review.**
7. **App mode** (development vs live) is not described on the Instagram pages. The create-app page says live data requires App Review. Whether Standard Access publishing works with the app left in Development mode is **UNVERIFIED** (expected yes for role holders).

Sources: https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/create-a-meta-app-with-instagram · https://developers.facebook.com/docs/instagram-platform/overview · https://developers.facebook.com/docs/instagram-platform/app-review · https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/get-started

## Auth
- **Authorize:** `GET https://www.instagram.com/oauth/authorize?client_id=&redirect_uri=&response_type=code&scope=&state=`
  - Optional: `force_reauth=true` forces IG credentials. `enable_fb_login` defaults to true. The changelog deprecated it Jun 14 2025 and re-added it Feb 6 2026.
- **Code:** valid 1 hour, single use. Strip the trailing `#_` from the code.
- **Short-lived token:** `POST https://api.instagram.com/oauth/access_token`, form body `client_id, client_secret, grant_type=authorization_code, redirect_uri, code`. Response: `access_token`, `user_id`, `permissions`. It is valid 1 hour.
- **Long-lived token (60 days):** `GET https://graph.instagram.com/access_token?grant_type=ig_exchange_token&client_secret=&access_token=`. Response: `access_token`, `token_type`, `expires_in` (~5183944 s). Server-side only.
- **Refresh:** `GET https://graph.instagram.com/refresh_access_token?grant_type=ig_refresh_token&access_token=`. The token must be at least 24 h old, unexpired, and have `instagram_business_basic`. It returns a new 60-day token. Tokens not refreshed within 60 days expire and cannot be refreshed.
- **Scopes:** `instagram_business_basic`, `instagram_business_content_publish`, `instagram_business_manage_comments`, `instagram_business_manage_messages` (`instagram_business_manage_insights` also exists). The old `business_*` values were deprecated Jan 27 2025. Deleting media needs `instagram_manage_contents` (added Dec 3 2025).
- **Revocation:** no revoke endpoint is documented for Instagram Login. The user removes the app in Instagram, and Meta calls your Deauthorize callback. **UNVERIFIED** beyond that.
- **Redirect URI:** must "exactly match" a URI saved in Business login settings (the dashboard may add a trailing slash), and the same URI must be sent on the token exchange. Docs show only HTTPS examples. **Whether `http://localhost` is accepted is UNVERIFIED.** Plan for an HTTPS redirect, or use the dashboard's **Generate token** for local dev.
- **Get IG user id:** `GET https://graph.instagram.com/v27.0/me?fields=user_id,username`

Sources: https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/business-login · https://developers.facebook.com/documentation/instagram-platform/changelog/

## Publish a Reel
Host `https://graph.instagram.com/v27.0`. Permissions: `instagram_business_basic` and `instagram_business_content_publish`.
1. **Create container:** `POST /{ig-user-id}/media`
   - Required: `media_type=REELS`, `video_url`.
   - Optional: `caption`, `share_to_feed` (true means Feed and Reels tabs, false means Reels tab only), `cover_url` (public JPEG; overrides `thumb_offset`), `thumb_offset` (ms, default 0), `audio_name` (renamable once), `collaborators` (≤3 usernames), `location_id`, `user_tags`, `is_ai_generated=true`, `trial_params={"graduation_strategy":"MANUAL"|"SS_PERFORMANCE"}`.
   - Returns `{"id":"<IG_CONTAINER_ID>"}`.
2. **Poll:** `GET /{container-id}?fields=status_code,status`
   - `status_code` values: `IN_PROGRESS`, `FINISHED` (ready), `ERROR`, `EXPIRED` (not published within 24 h), `PUBLISHED`.
   - On `ERROR`, `status` holds an error subcode.
   - Meta recommends polling "once per minute, for no more than 5 minutes".
   - Container field `copyright_check_status` {`status`, `matches_found`} is also available.
3. **Publish:** `POST /{ig-user-id}/media_publish?creation_id=<IG_CONTAINER_ID>` returns `{"id":"<IG_MEDIA_ID>"}`.

**Hosting:** `video_url` "must be hosted on a publicly accessible server at the time of the attempt". Meta fetches it with cURL, so use a public HTTPS URL that stays up until `FINISHED`.

**Resumable upload is NOT available with Instagram Login.** `upload_type=resumable` is "Only for apps that have implemented Facebook Login for Business" (Facebook Login or Unified Login). For reference, the flow there is: create the container with `upload_type=resumable`, then `POST https://rupload.facebook.com/ig-api-upload/<API_VERSION>/<IG_CONTAINER_ID>`.
- For a local file, send headers `Authorization: OAuth <TOKEN>`, `offset: 0`, `file_size: <bytes>`, with the binary body.
- For a hosted file, send `file_url: <url>` in place of the body.

The adapter must therefore stage the file at a public URL (for example a pre-signed object-storage URL).

Sources: https://developers.facebook.com/documentation/instagram-platform/content-publishing.md · https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media · https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-container

## Scheduling
**Not supported.** The API has no scheduled-publish parameter. The docs only tell apps that "schedule posts to be published in the future" to enforce the rate limit themselves. To schedule, store the job and run create, poll and publish at the target time. Containers expire after 24 h, so create them close to publish time.
Source: https://developers.facebook.com/documentation/instagram-platform/content-publishing.md

## Read-back
`GET /{ig-media-id}?fields=id,caption,media_type,media_product_type,media_url,permalink,thumbnail_url,timestamp,shortcode,username,like_count,comments_count,is_shared_to_feed,media_audio_type,copyright_check_information`
- `media_type` is `VIDEO` for a published Reel (`CAROUSEL_ALBUM`/`IMAGE`/`VIDEO`). Use `media_product_type`=`REELS` (values `AD`, `FEED`, `STORY`, `REELS`) to identify it.
- **Caveat:** the IG Media reference marks `caption` and `media_product_type` as "Available for Instagram API with Facebook Login only". This conflicts with the publishing guide's advice to check `media_product_type`. **UNVERIFIED on graph.instagram.com — test and treat both as optional.**
- `timestamp`: ISO 8601 UTC.
- `thumbnail_url`: VIDEO only.

Source: https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media.md

## List and download own media (back catalog)
- `GET /{ig-user-id}/media?fields=...&limit=` returns a maximum of "10K of the most recently created media". Stories are excluded (use `/{ig-user-id}/stories`).
- **Pagination:** the Instagram Login get-started example returns `paging.cursors.before/after`. The reference page also documents time-based `since`/`until` (Unix timestamps). Follow `paging.next` when present (**UNVERIFIED** for IG Login).
- **`media_url` omitted** (changelog Jul 30 2026; still HTTP 200):
  - "The video contains copyrighted or licensed audio, including audio added from the Instagram audio library, or it has been flagged for a copyright violation." This applies to all video media "even when the app user owns the media".
  - A Reel whose owner turned off downloads: applies "only on endpoints that read other users' media … Reading your own media through `GET /<IG_USER_ID>/media` or `GET /<IG_MEDIA_ID>` is not affected".
  - Image media and carousel containers are not affected, but carousel video children can be.
  - Meta's advice: "Treat `media_url` as an optional field in your app and fall back to `permalink` or `thumbnail_url` when it is absent."
- **`copyright_check_information`:** has `status` (`completed`/`error`/`in_progress`/`not_started`) and `matches_found`. When violating, it returns `copyright_matches[]` with mitigation actions (`BLOCK`/`MUTE`).
- **Resolution of the `media_url` video:** not documented (**UNVERIFIED**). The download URL is a CDN link. Download promptly; expiry is **UNVERIFIED**.

Sources: https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media.md · https://developers.facebook.com/documentation/instagram-platform/changelog/ · https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/get-started

## Limits
- **Publishing:** the content-publishing guide says "100 API-published posts within a 24-hour moving period", enforced on `media_publish`. The same page, the `media_publish` reference and the `content_publishing_limit` sample all say **50**. **Read the live value instead of hardcoding it:** `GET /{ig-user-id}/content_publishing_limit?fields=quota_usage,config&since=<unix ≤24h ago>` returns `{"data":[{"quota_usage":2,"config":{"quota_total":50,"quota_duration":86400}}]}`.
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
- 9004/2207052: `video_url` not fetchable. Fix hosting.
- -2/2207020: container expired. Create a new one.
- Graph 506: duplicate post.

**Uncertain:**
- 4/2207051: "We restrict certain activity…" (treated as spam). Do not auto-retry; surface it to the user.
- A `media_publish` timeout or 5xx: the post may have gone live. Before retrying, check container `status_code` (`PUBLISHED`?) or list recent media.
- Container `ERROR` with an unlisted `status` subcode.

Codes 32 and 613 are not listed on the Graph error page (**UNVERIFIED**; treat as limit).

Sources: https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/error-codes · https://developers.facebook.com/docs/graph-api/guides/error-handling
