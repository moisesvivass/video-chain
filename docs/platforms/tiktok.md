# TikTok

Researched Dec 2026 from developers.tiktok.com only. Base API host: `https://open.tiktokapis.com`. All JSON bodies are `Content-Type: application/json; charset=UTF-8` with `Authorization: Bearer {access_token}`. Each response has an `error` object (`code`, `message`, `log_id`/`logid`, spelled both ways in the docs), and `error.code == "ok"` means success.

## Developer setup (step by step, for a semi-technical person)
Sources: https://developers.tiktok.com/docs/en/getting-started-create-an-app , https://developers.tiktok.com/docs/en/add-a-sandbox , https://developers.tiktok.com/doc/login-kit-desktop , https://developers.tiktok.com/doc/login-kit-web , https://developers.tiktok.com/doc/content-posting-api-get-started , https://developers.tiktok.com/docs/en/content-sharing-guidelines

1. Sign up at developers.tiktok.com with an email. An organization is recommended. An individual account is allowed.
2. Open Manage apps, click **Connect an app**, and pick the owner.
3. Fill in the app details: icon (1024x1024 JPEG/PNG, up to 5 MB), name, category and description. Then add the platform (Web or Desktop needs an official website URL).
4. Verify URLs. Apps created after Sep 9, 2024 must verify their Terms of Service, Privacy Policy and website URLs. The Content Posting API always requires URL verification, by domain or by URL prefix.
5. Add the products **Login Kit** (set the redirect URIs), **Content Posting API** (turn on the **Direct Post** configuration) and, for `video.list`, the product that exposes it (likely Display API: UNVERIFIED which product name). Then add scopes.
6. Sandbox: switch the app toggle to **Sandbox**, then **Create Sandbox**. You can have up to 5 sandboxes and up to 10 **target users**, which must be TikTok accounts you own, added by logging in. They can take up to 1 hour to appear. Sandbox gives "no access to Content Posting API for public videos", so it is private only. That private Direct Post works in sandbox is implied but UNVERIFIED.
7. Redirect URIs: up to 10 per app, each under 512 chars, absolute, static (no query string, no `#`).
   - **Web:** must be `https`. Whether localhost works is not stated (UNVERIFIED).
   - **Desktop:** host must be `localhost` or `127.0.0.1` with a port. `http` is allowed, and a wildcard port `*` is supported. Examples: `http://localhost:3455/callback/`, `http://127.0.0.1:*/callback/`. An earlier private chain connected through a Desktop app with `http://localhost:<port>`, PKCE (hex challenge) and the account added as a Sandbox target user; it never posted.
8. App review: describe each product and scope, and upload 1 to 5 demo videos (max 50 MB each). Statuses are Draft, In review, Live and Not approved. Review time is not stated.
9. Content Posting **audit** (separate from app review): apply at https://developers.tiktok.com/application/content-posting-api. Until the client is audited:
   - All posts are `SELF_ONLY` (private).
   - The posting account must be set to private at the time of posting. Otherwise you get `unaudited_client_can_only_post_to_private_accounts`, also for a `SELF_ONLY` post (seen live on Dec 12 2026).
   - creator_info tells the two apart before posting: only a public account is offered `PUBLIC_TO_EVERYONE`, and only a private one `FOLLOWER_OF_CREATOR` (see the table below; on Dec 12 2026 a public account got `PUBLIC_TO_EVERYONE`, `MUTUAL_FOLLOW_FRIENDS`, `SELF_ONLY`). The chain asks it when it shows the post for approval, and refuses a direct post from a public account unless `audited_app` is set. A draft (`inbox`) goes through whatever the account.
   - At most 5 users can post in a 24-hour window.
   - Audited clients get a 24-hour active-creator cap based on the estimates in the audit form.

## Auth
Sources: https://developers.tiktok.com/doc/login-kit-desktop , https://developers.tiktok.com/docs/en/oauth-get-a-user-access-token , https://developers.tiktok.com/docs/en/oauth-refresh-a-user-access-token , https://developers.tiktok.com/docs/en/oauth-revoke-a-user-access-token , https://developers.tiktok.com/doc/oauth-user-access-token-management , https://developers.tiktok.com/docs/en/tiktok-api-scopes

- **Authorize:** `GET https://www.tiktok.com/v2/auth/authorize/` with `client_key`, `scope` (comma-separated), `redirect_uri`, `state`, `response_type=code`, `code_challenge`, `code_challenge_method=S256`. Web also accepts `disable_auto_auth` (0/1).
  - The callback returns `code`, `scopes`, `state`, or `error` and `error_description`.
  - Users can deny individual scopes, so check the `scopes` value you get back.
- **PKCE:** required for desktop and mobile. `code_verifier` is 43 to 128 unreserved characters, new for every request.
  - **Gotcha:** `code_challenge` is the HEX-encoded SHA-256 of the verifier, not base64url as in RFC 7636.
- **Token:** `POST https://open.tiktokapis.com/v2/oauth/token/`, sent as `application/x-www-form-urlencoded`. Body: `client_key`, `client_secret`, `code` (URL-decoded), `grant_type=authorization_code`, `redirect_uri`, `code_verifier` (desktop and mobile).
  - Response: `access_token`, `expires_in`, `refresh_token`, `refresh_expires_in`, `open_id`, `scope`, `token_type=Bearer`.
  - The docs say the client secret stays on a server. For a desktop app that runs the exchange itself, this is a risk the developer accepts.
- **Lifetimes:** the access token lasts 2 h and the refresh token 180 days. Use the returned seconds rather than hard-coding them.
- **Refresh:** the same token URL with `client_key`, `client_secret`, `grant_type=refresh_token`, `refresh_token`. Refresh tokens **rotate**: store the new one every time, because reusing an old one breaks refresh and forces the user to reauthorize. The chain refreshes under `refresh.lock` and re-reads the stored token once it holds the lock, so two runs never spend the same refresh token.
- **Revoke:** `POST https://open.tiktokapis.com/v2/oauth/revoke/` (form-encoded) with `client_key`, `client_secret`, `token`.
- **Scopes:**

| Scope | What it allows |
|---|---|
| `user.info.basic` | Profile: open id, avatar, display name |
| `video.publish` | Direct Post, creator_info, status |
| `video.upload` | Upload to inbox (draft), status |
| `video.list` | Read the user's public videos |

## Query creator info
Source: https://developers.tiktok.com/doc/content-posting-api-reference-query-creator-info

`POST /v2/post/publish/creator_info/query/` (scope `video.publish`, no body needed, 20 req/min per token). It returns `data` with these fields:

| Field | Type | Meaning |
|---|---|---|
| `creator_avatar_url` | string | Avatar URL, expires after 2 h |
| `creator_username` | string | Creator's unique ID |
| `creator_nickname` | string | Display name |
| `privacy_level_options` | list | Public account: `PUBLIC_TO_EVERYONE`, `MUTUAL_FOLLOW_FRIENDS`, `SELF_ONLY`. Private account: `FOLLOWER_OF_CREATOR`, `MUTUAL_FOLLOW_FRIENDS`, `SELF_ONLY` |
| `comment_disabled` | bool | Comments are off in the creator's settings |
| `duet_disabled` | bool | Duets are off in the creator's settings |
| `stitch_disabled` | bool | Stitches are off in the creator's settings |
| `max_video_post_duration_sec` | int32 | Longest video this creator can post, in seconds |

**This call is required before every post.** The guidelines say the app must use the latest creator info and show the creator's nickname. It must stop if the creator can't post (the call may return `spam_risk_too_many_posts`, `spam_risk_user_banned_from_posting` or `reached_active_user_cap` with HTTP 200), check the video duration, and offer a privacy dropdown with no default.

## Direct post
Sources: https://developers.tiktok.com/doc/content-posting-api-reference-direct-post , https://developers.tiktok.com/doc/content-posting-api-media-transfer-guide , https://developers.tiktok.com/docs/en/content-sharing-guidelines

`POST /v2/post/publish/video/init/` (scope `video.publish`, 6 req/min per token).

`post_info` fields:

| Field | Type | Notes |
|---|---|---|
| `privacy_level` | string, required | Must be one of `privacy_level_options` |
| `title` | string | The caption, max 2200 UTF-16 runes. Hashtags and mentions are parsed |
| `disable_comment` | bool | |
| `disable_duet` | bool | |
| `disable_stitch` | bool | |
| `video_cover_timestamp_ms` | int32 | Cover frame. Defaults to the first frame |
| `brand_content_toggle` | bool | Paid partnership. Branded content can't be `SELF_ONLY` |
| `brand_organic_toggle` | bool | Promotes the creator's own business |
| `is_aigc` | bool | Marks the video as AI-generated |

`source_info` fields:
- `source`: `FILE_UPLOAD` or `PULL_FROM_URL`.
- For `FILE_UPLOAD`: `video_size`, `chunk_size`, `total_chunk_count` (all int64).
- For `PULL_FROM_URL`: `video_url`. It must be https with no redirects, on a domain or URL prefix verified in the portal, and must stay reachable for up to 1 h. Otherwise you get `url_ownership_unverified`.

The response has `data.publish_id` (max 64 chars) and, for `FILE_UPLOAD` only, `data.upload_url` (valid 1 h).

**Chunk PUT** to the full `upload_url` (keep its query string):
- **Headers:** `Content-Type` (`video/mp4`, `video/quicktime` or `video/webm`), `Content-Length`, and `Content-Range: bytes {first}-{last}/{total}`.
- **Chunk size:** chunks are 5 MB to 64 MB. The last chunk may be up to 128 MB.
- **Small and large files:** a file under 5 MB goes in one chunk with `chunk_size = video_size`. A file over 64 MB must be split.
- **Chunk count:** `total_chunk_count = floor(video_size / chunk_size)`, between 1 and 1000.
- **Order:** chunks go sequentially, all to the same URL.
- **Responses:**

| Code | Meaning |
|---|---|
| 206 | More chunks expected. The `Content-Range` header shows the bytes received |
| 201 | Upload complete |
| 400 | Bad headers or length mismatch |
| 403 | `upload_url` expired |
| 404 | No upload task matches the URL |
| 416 | Range doesn't match the upload progress |
| 5xx | Retry the chunk |

**Upload to inbox (draft):** `POST /v2/post/publish/inbox/video/init/` (scope `video.upload`, 6 req/min). It takes only `source_info` (no `post_info`) and uses the same upload flow. The creator finishes the post in the app. Limit: at most 5 pending shares per 24 h, otherwise `spam_risk_too_many_pending_share`.

## Commercial content and the consent line
Sources: https://developers.tiktok.com/docs/en/content-posting-api-reference-direct-post (updated Aug 24 2026) , https://developers.tiktok.com/docs/en/content-sharing-guidelines (updated Aug 4 2026)

- The direct post reference marks `brand_content_toggle` as **required**. A private sandbox post on Dec 9 2026 went out without it, so TikTok does not enforce it there (inferred from that run). The chain now sends both `brand_organic_toggle` and `brand_content_toggle` on every direct post, `false` unless the person turns one on.
- `brand_organic_toggle`: the video promotes the creator's own business. TikTok labels it "Promotional content".
- `brand_content_toggle`: a paid partnership with a third party. TikTok labels it "Paid partnership", also when both are on.
- **Branded content can't be private** ("only me"). An app TikTok has not audited posts only `SELF_ONLY`, so a paid partnership from such an app goes as a draft, marked in the TikTok app. The chain refuses a private direct post with `brand_content_toggle` before approval.
- **Consent line** before the button, in TikTok's words: "By posting, you agree to TikTok's Music Usage Confirmation" (https://www.tiktok.com/legal/page/global/music-usage-confirmation/en), or with branded content "By posting, you agree to TikTok's Branded Content Policy and Music Usage Confirmation" (https://www.tiktok.com/legal/page/global/bc-policy/en). The chain shows it on the approval page and in the approval card. A draft has none: the creator agrees in the app.
- Still different from the guidelines, on purpose: privacy is not a dropdown with no default. The chain picks the most private level the app may use (`SELF_ONLY` until audited) unless the person chooses, and shows it on the approval page before consent. Comment, duet and stitch follow TikTok's defaults (on) unless the person turns them off; the guidelines want them off by default. Both would matter only for the audit, which TikTok does not grant to personal apps ([going-public.md](going-public.md)).

## Status
Source: https://developers.tiktok.com/doc/content-posting-api-reference-get-video-status

`POST /v2/post/publish/status/fetch/` with body `{"publish_id": "..."}` (scope `video.publish` or `video.upload`, 30 req/min).

`data` fields:

| Field | Type | Meaning |
|---|---|---|
| `status` | string | See the values below |
| `fail_reason` | string | Set when `status` is `FAILED` |
| `publicaly_available_post_id` | list<int64> | Misspelling is official. Returned only when the post is public and has passed moderation |
| `uploaded_bytes` | int64 | Progress for `FILE_UPLOAD` |
| `downloaded_bytes` | int64 | Progress for `PULL_FROM_URL` |

`status` values:
- `PROCESSING_UPLOAD` (FILE_UPLOAD in progress)
- `PROCESSING_DOWNLOAD` (PULL_FROM_URL in progress)
- `SEND_TO_USER_INBOX` (inbox flow: the creator was notified)
- `PUBLISH_COMPLETE`
- `FAILED`

`fail_reason` values:

| Group | Values |
|---|---|
| File checks | `file_format_check_failed`, `duration_check_failed`, `frame_rate_check_failed`, `picture_size_check_failed` |
| Retryable | `internal`, `video_pull_failed`, `photo_pull_failed` (retry only if the URL is valid) |
| Do not retry | `publish_cancelled`, `auth_removed`, `spam_risk_too_many_posts`, `spam_risk_user_banned_from_posting`, `spam_risk_text`, `spam_risk` |

Status errors: `invalid_publish_id` and `token_not_authorized_for_specified_publish_id` (400).

## Scheduling
Source: https://developers.tiktok.com/doc/content-posting-api-reference-direct-post

**No.** The init request has no schedule or publish-time field, so a post goes out once processing finishes. To schedule, the app must hold the post and call init at the chosen time.

## Read-back and list own videos
Sources: https://developers.tiktok.com/doc/tiktok-api-v2-video-list , https://developers.tiktok.com/doc/tiktok-api-v2-video-query , https://developers.tiktok.com/doc/tiktok-api-v2-video-object

- **List:** `POST /v2/video/list/?fields=id,title,...` (scope `video.list`).
  - Body: `cursor` (ms timestamp) and `max_count` (default 10, max 20).
  - Returns `data.videos`, `data.cursor`, `data.has_more`.
  - Returns **public** videos only, newest first. So `SELF_ONLY` posts from an unaudited client will not show up (inferred).
- **Query:** `POST /v2/video/query/?fields=...` with body `{"filters":{"video_ids":[...]}}` (max 20 IDs, own videos only).
- **Fields:**

| Field | Type | Notes |
|---|---|---|
| `id` | string | |
| `create_time` | int64 | Unix seconds |
| `cover_image_url` | string | Link expires after 6 h |
| `share_url` | string | |
| `video_description` | string | Max 150 |
| `duration` | int32 | Seconds |
| `height` | int32 | |
| `width` | int32 | |
| `title` | string | Max 150 |
| `embed_html` | string | |
| `embed_link` | string | |
| `like_count` | int32 | |
| `comment_count` | int32 | |
| `share_count` | int32 | |
| `view_count` | int64 | |
| `is_aigc` | bool | |

- **Confirmed: there is no download or play URL field.** Only `share_url`, `embed_link` and `embed_html` link to the video.

## Limits
Sources: https://developers.tiktok.com/doc/content-posting-api-media-transfer-guide , https://developers.tiktok.com/docs/en/content-sharing-guidelines , https://developers.tiktok.com/doc/tiktok-api-v2-rate-limit

- **Video specs:**

| Spec | Limit |
|---|---|
| Container | MP4 (recommended), WebM, MOV |
| Codec | H.264 (recommended), H.265, VP8, VP9 |
| Frame rate | 23 to 60 fps |
| Width and height | 360 to 4096 px each |
| File size | Max 4 GB |
| Duration | Up to 10 min via the API, but capped by the creator's `max_video_post_duration_sec` (3, 5 or 10 min) |

- **Aspect ratio:** not specified (UNVERIFIED).
- **Caption:** `title` is up to 2200 UTF-16 runes. Read-back `title` and `video_description` are max 150, and the mismatch is as documented.
- **Posting caps:**
  - About 15 Direct Posts per day per creator ("typically"), shared across all API clients.
  - Unaudited clients: 5 posting users per 24 h, `SELF_ONLY` only.
  - Audited clients: a per-client 24 h active-creator cap.
  - Inbox: 5 pending shares per 24 h.
- **Rate limits per user token, per minute:**

| Endpoint | Limit |
|---|---|
| `video/init` and `inbox/video/init` | 6 |
| `creator_info` | 20 |
| `status/fetch` | 30 |
| `video/list`, `video/query`, `user/info` | 600 (sliding window) |

## Errors
Sources: https://developers.tiktok.com/doc/content-posting-api-reference-direct-post , https://developers.tiktok.com/doc/tiktok-api-v2-error-handling , https://developers.tiktok.com/doc/content-posting-api-reference-get-video-status

| error.code (HTTP) | Class |
|---|---|
| 5xx / `internal_error`, fail_reason `internal`; chunk PUT 5xx | transient (retry with backoff) |
| `rate_limit_exceeded` (429) | limit (wait about 60 s) |
| `spam_risk_too_many_posts` (403, or 200 on creator_info) | limit (wait 24 h) |
| `spam_risk_too_many_pending_share` (403) | limit (24 h) |
| `reached_active_user_cap` (403 / 200) | limit (client quota, wait 24 h) |
| `access_token_invalid` (401) | auth (refresh once, then reconnect) |
| `scope_not_authorized` (401), `scope_permission_missed` (400), fail_reason `auth_removed` | auth (reconnect) |
| `unaudited_client_can_only_post_to_private_accounts` (403) | invalid (account must be private, or audit) |
| `privacy_level_option_mismatch` (403) | invalid (re-query creator_info) |
| `url_ownership_unverified` (403) | invalid (config) |
| `invalid_param` / `invalid_params` (400), `invalid_file_upload` (400), `invalid_publish_id`, `token_not_authorized_for_specified_publish_id` | invalid |
| fail_reason `*_check_failed`, `spam_risk_text`, `spam_risk`, `spam_risk_user_banned_from_posting` | invalid (do not retry) |
| fail_reason `video_pull_failed` | transient if the URL is known good, else invalid |
| chunk PUT 403 (expired URL) / 404 / 416 | uncertain: the post exists since init and its last chunk may have arrived; never init again without a person |
| Timeout or network drop after init succeeded; status stuck in `PROCESSING_*` | uncertain (poll status by `publish_id` before re-posting, to avoid duplicates) |
