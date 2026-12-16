# Facebook Pages

Researched Dec 2026 against developers.facebook.com. Current Graph API version in the docs is **v27.0**. "UNVERIFIED" means it could not be confirmed in official docs.

## Developer setup (step by step, for a semi-technical person)
Sources: https://developers.facebook.com/docs/development/create-an-app/ , https://developers.facebook.com/documentation/pages-api/create-an-app , https://developers.facebook.com/docs/graph-api/overview/access-levels , https://developers.facebook.com/docs/facebook-login/security , https://developers.facebook.com/docs/video-api/guides/reels-publishing

1. At developers.facebook.com > My Apps > Create App, pick the use case **"Manage everything on your Page"**. It adds `business_management`, `pages_show_list` and `public_profile` by default (these can't be removed).
2. In Dashboard > that use case, click **Add** next to `pages_read_engagement` and `pages_manage_posts`. These three are what the Reels guide requires: `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`. `publish_video` is **not** required by the Reels or video publishing guides.
3. **App Review is not needed for your own Page.** Business apps get **Standard Access** automatically. With Standard Access, permissions work only for people who have a role on the app (admin, developer or tester). App Review, Advanced Access and Business Verification are needed only to serve other users. Keep the app in development mode.
4. The Facebook user must hold a role on the Page that allows the **`CREATE_CONTENT`** task (to publish) and the `MANAGE` task (to list videos).
5. **Redirect URI:** add it to Facebook Login > Settings > **Valid OAuth Redirect URIs**. Strict Mode is mandatory, so the URI must match exactly. "Enforce HTTPS" is on. A 2018 Meta blog post says `http://localhost` still works **only while the app is in development mode** (https://developers.facebook.com/blog/post/2018/06/08/enforce-https-facebook-login/). Confirmed live on Dec 9 2026 for an app in development mode: Meta accepts the `http://localhost:8765/callback` redirect without registering it (it says so when you try), but only after a **Website** platform with Site URL `http://localhost:8765/` is added under App settings > Basic. A Live app is still **UNVERIFIED**.
6. Get a Page token: run OAuth (below), or use Graph API Explorer (select the permissions, then `GET /me/accounts`).
7. The app must show users a disclosure about how their reels are used. Publishing to a Page is always public.

## Auth
Sources: https://developers.facebook.com/docs/facebook-login/guides/advanced/manual-flow , https://developers.facebook.com/docs/facebook-login/guides/access-tokens/get-long-lived , https://developers.facebook.com/docs/graph-api/reference/user/permissions/

- **Dialog:** `https://www.facebook.com/v27.0/dialog/oauth?client_id={app-id}&redirect_uri={uri}&state={csrf}&response_type=code&scope=pages_show_list,pages_read_engagement,pages_manage_posts`
- **Code to token:** `GET https://graph.facebook.com/v27.0/oauth/access_token?client_id=&redirect_uri=&client_secret=&code=` returns `access_token`, `token_type`, `expires_in`. This is a short-lived user token that lasts hours. Call it from the server only.
- **Long-lived user token:** `GET https://graph.facebook.com/v27.0/oauth/access_token?grant_type=fb_exchange_token&client_id=&client_secret=&fb_exchange_token={short-token}`. It lasts about 60 days (`expires_in` around 5183944). An expired token can't be exchanged; the user must log in again.
- **Page token:** `GET https://graph.facebook.com/v27.0/{user-id}/accounts?access_token={long-lived-user-token}` (or `/me/accounts`). It returns `id`, `name`, `tasks` and `access_token` for each Page. A Page token obtained from a long-lived user token has **no expiration date**. It is invalidated by a password change, lost Page role, revoked permissions, and similar events.
- **Inspect:** `GET https://graph.facebook.com/debug_token?input_token=&access_token={app-token}` returns `is_valid`, `expires_at`, `scopes`, `app_id`, `user_id`.
- **Revoke:** `DELETE /{user-id}/permissions` de-authorizes the app. `DELETE /{user-id}/permissions/{permission-name}` revokes one permission.

## Publish a Reel
Source: https://developers.facebook.com/docs/video-api/guides/reels-publishing , https://developers.facebook.com/docs/graph-api/reference/page/video_reels/

Use the Page token for all calls.
1. **Start:** `POST https://graph.facebook.com/v27.0/{page-id}/video_reels` with `upload_phase=start`. Returns `video_id` and `upload_url`.
2. **Upload:** `POST https://rupload.facebook.com/video-upload/v27.0/{video-id}` with these headers:
   - `Authorization: OAuth {page-token}`
   - local file: `offset: 0`, `file_size: {bytes}`, and the binary as the body
   - hosted file: `file_url: {https url}` instead. The URL needs no auth, its robots.txt must allow facebookexternalhit, and fbcdn URLs are rejected.
   - Returns `{"success": true}`.
   - **Resume:** `GET /{video-id}?fields=status`, then re-POST with `offset` = `uploading_phase.bytes_transfered` (Meta's spelling).
3. **Finish/publish:** `POST https://graph.facebook.com/v27.0/{page-id}/video_reels` with these parameters:
   - `upload_phase=finish`, `video_id`
   - `video_state` (required): `PUBLISHED`, `SCHEDULED` or `DRAFT`
   - `description` (hashtags allowed), `title`
   - `scheduled_publish_time` (only with `SCHEDULED`)
   - optional: `is_ai_generated` (bool, default false), `place` (Page id)
   - No branded content or paid partnership parameter (checked Dec 12 2026, https://developers.facebook.com/documentation/video-api/guides/reels-publishing): the label is set in the Facebook app.
   - Returns `{"success": true}`. The reference lists the return fields as `video_id`, `upload_url`, `success`, `message`, `post_id`.
- **Alternative (plain video, not a Reel):** use the Resumable Upload API. `POST /v27.0/{app-id}/uploads` (`file_name`, `file_length`, `file_type=video/mp4`) returns `upload:{session}`. Then `POST /v27.0/upload:{session}` with headers `file_offset: 0` and `Authorization: OAuth {user-token}` returns handle `h`. Then `POST https://graph-video.facebook.com/v27.0/{page-id}/videos` with `title`, `description`, `fbuploader_video_file_chunk={h}`; this endpoint also accepts `published=false` + `scheduled_publish_time` + `unpublished_content_type=SCHEDULED`. Sources: https://developers.facebook.com/docs/video-api/guides/publishing , https://developers.facebook.com/docs/graph-api/reference/page/videos/ . Prefer `video_reels` for 9:16 shorts.

## Scheduling
Source: https://developers.facebook.com/docs/video-api/guides/reels-publishing

- Reels: `scheduled_publish_time` is a **Unix timestamp (seconds)**. It must be **more than 10 minutes** ahead and **no more than 29 days** ahead. Requires `video_state=SCHEDULED`.
- Plain `/videos`: the window is 10 minutes to 6 months (https://developers.facebook.com/docs/graph-api/reference/page/videos/).
- Meta recommends your app enforce the 30-per-24h publish cap on scheduled posts too.

## Status and read-back
Source: https://developers.facebook.com/docs/video-api/guides/reels-publishing

`GET /v27.0/{video-id}?fields=status` returns a `status` object:
- `video_status`: `uploading`, `upload_complete`, `upload_failed`, `processing`, `ready`, `error`, `expired`
- `uploading_phase`: `status`, `bytes_transfered`, `source_file_size`, `errors`
- `processing_phase`: `status`, `error`
- `publishing_phase`: `status`, `publish_status` (`draft` / `scheduled` / `published` / `error`), `publish_time` (unix), `error`
- Each phase `status` is one of `not_started`, `in_progress`, `complete` (the text also says `completed`; accept both), `error`.

Read-back: `GET /{video-id}?fields=id,description,permalink_url,created_time,updated_time,picture,source` (field set shown in Video API samples). The `title` field: the v3.2-era Video reference lists `name`, not `title` (**UNVERIFIED** which one current versions return). `length` and `published` are **UNVERIFIED**: the official Video node reference page carries a "removed after v3.2" banner and lists neither field. `post_id` comes back from the video_reels finish call. Copyright check: `GET /{video-id}?fields=copyright_check_information`.

## List own videos (back catalog)
Sources: https://developers.facebook.com/docs/video-api/guides/get-videos , https://developers.facebook.com/docs/video-api/guides/reels-publishing

- Reels: `GET /v27.0/{page-id}/video_reels`. Optional `since` and `until` filters accept `today`, `yesterday`, unix epoch or `yyyy-mm-dd`.
- All videos: `GET /v27.0/{page-id}/videos`. Needs a Page token, the `MANAGE` task and `pages_read_engagement`. The documented example returns `id`, `description`, `updated_time`. Pagination is presumed to be the standard Graph `paging.cursors` (UNVERIFIED for this edge).
- Download URL: the Video node `source` field is "a URL to the raw, playable video file". Whether it is returned for Page Reels in v27 is **UNVERIFIED**.

## Limits
Source: https://developers.facebook.com/docs/video-api/guides/reels-publishing , https://developers.facebook.com/docs/graph-api/overview/rate-limiting

- Reels spec:
  - format: .mp4 recommended
  - aspect ratio: **9:16** (the error text allows 16:9 to 9:16)
  - resolution: 1080x1920 recommended, **540x960 minimum**
  - frame rate: **24 to 60 fps**, fixed, progressive
  - duration: **3 to 90 s** (60 s if the Reel is shared as a Page story)
  - video: H.264/H.265 (VP9, AV1 also OK), 4:2:0, closed GOP 2 to 5 s
  - audio: AAC-LC 48 kHz stereo, 128 kbps or higher
- Max file size and description/title length: **UNVERIFIED** (not stated).
- Publishing cap: **30 API-published Reels per Page per rolling 24 h** (`POST /{page-id}/video_reels`).
- Pages rate limit (Business Use Case, Page token): 4800 x engaged users per 24 h. Read the `X-Business-Use-Case-Usage` header; `estimated_time_to_regain_access` is in minutes. `X-App-Usage` reports platform limits.

## Errors
Sources: https://developers.facebook.com/docs/graph-api/guides/error-handling , https://developers.facebook.com/docs/graph-api/overview/rate-limiting , https://developers.facebook.com/docs/video-api/guides/reels-publishing , https://developers.facebook.com/docs/graph-api/reference/page/video_reels/

Error shape: `{"error":{"message","type","code","error_subcode","error_user_title","error_user_msg","fbtrace_id"}}`. Log `fbtrace_id`.

| Code / subcode | Meaning | Class |
|---|---|---|
| 1, 2 | Unknown / service down | transient (retry with backoff) |
| 6000 | Problem uploading the video file | transient (retry; new session if it repeats) |
| upload `OffsetInvalidError` | Wrong offset | transient (resume from `bytes_transfered`) |
| upload `PartialRequestError` | Partial request | transient (check `file_size`, retry) |
| upload `ProcessingFailedError` | Processing failed | uncertain (retry once, then new session) |
| 4, 17, 32, 613, 80001, 341 | Rate or app limits | limit (wait; use the BUC header) |
| 30-per-24h Reels cap | Publish cap reached (exact code UNVERIFIED) | limit |
| 368 | Temporarily blocked (policy) | limit (wait), or invalid if it repeats |
| 190, 102, OAuthException; subcodes 458, 460, 463, 467 | Token expired, revoked or invalid | auth (reconnect) |
| subcodes 459, 464 | User must fix the account on facebook.com | auth (user action) |
| subcode 492 | User lacks a Page role | auth |
| 10, 200-299, 3 | Permission missing | auth (re-request scope) |
| 100 | Invalid or missing parameter | invalid |
| 1363040 | Aspect ratio outside 16:9 to 9:16 | invalid |
| 1363127 | Resolution under 540x960 | invalid |
| 1363128 | Duration outside 3 to 90 s | invalid |
| 1363129 | Frame rate outside 24 to 60 | invalid |
| 506 | Duplicate post | invalid (change content) |
| 104 | Incorrect signature | invalid (config bug) |
| `video_status=expired` / `upload_failed` | Session died | uncertain (reconcile, then a person decides; never a new session on its own) |
| Network timeout on finish | Publish may have happened | uncertain (check `publishing_phase` before retrying) |

## The account's name

`GET /{page-id}?fields=name,username` gives the Page's name, and its username if it has one. Confirmed on a real test account on Dec 11 2026. The review screen and `connect` use it, so
the person sees the account and not an id.
