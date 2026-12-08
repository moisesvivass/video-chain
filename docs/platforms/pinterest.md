# Pinterest

API v5. Base URL `https://api.pinterest.com/v5`. Researched Dec 2026 against developers.pinterest.com and help.pinterest.com. The API reference pages embed the OpenAPI spec, which is the source for field names and limits below.

## Developer setup (step by step, for a semi-technical person)
Source: https://developers.pinterest.com/docs/getting-started/connect-app/ , https://developers.pinterest.com/docs/key-concepts/access-tiers/

1. Log in to (or create) a **business account**. It administers the app. Verify its email.
2. Go to **My apps** (https://developers.pinterest.com/apps/) and accept the Developer Terms.
3. Click **Connect app** and fill in the form. The name needs 3+ Latin letters or digits and must not contain "Pinterest". You submit a request for **Trial access**. Trial is often denied because of an inaccurate or private privacy policy or a vague app description.
4. Pinterest reviews the request and emails you. Once approved, the app ID and secret appear in My apps.
5. Go to My apps, then **Manage**, then **Configure**, then **Redirect URIs**, and **Add** one. You can add several. The `redirect_uri` must match a listed URI exactly, and it must not redirect again. The docs suggest localhost for testing, and the token example uses `http://localhost/`. Whether plain-http non-localhost is allowed: UNVERIFIED.
6. **Trial vs Standard:** with Trial, boards and Pins you create are "only visible to their creator as Sandbox entities", meaning not public. Standard is needed for public Pins and higher limits.
7. **Upgrade:** in My apps, click **Upgrade** on the app card. Confirm the use case and privacy policy link, upload a **demo video**, and submit. The video must show the OAuth flow and a live API action. A terminal or Postman recording is fine, even for a single-user app. It must not show credential or cookie collection, or wireframes only. Pinterest emails the decision. Appeals go through the Help Center.
8. Apps registered on or after **Sep 14 2026** may get `403 PINNER_DATA_ACCESS_DENIED` when they read boards or Pins for non-business users without Pinterest's authorization.

## Auth
Source: https://developers.pinterest.com/docs/getting-started/set-up-authentication-and-authorization/ , https://developers.pinterest.com/docs/api/v5/oauth-token/ , https://developers.pinterest.com/docs/api/v5/token-revoke/

- **Authorize:** `GET https://www.pinterest.com/oauth/?client_id=&redirect_uri=&response_type=code&scope=boards:read,pins:read,pins:write,user_accounts:read&state=`. Scopes are separated by commas or spaces. Add `boards:write` to create boards.
- **Token:** `POST https://api.pinterest.com/v5/oauth/token`, `Content-Type: application/x-www-form-urlencoded`, `Authorization: Basic base64(client_id:client_secret)`.
  - Exchange the code: `grant_type=authorization_code&code=&redirect_uri=`
  - Refresh: `grant_type=refresh_token&refresh_token=` (an optional `scope` requests a subset)
- **Response:** `access_token` (prefix `pina`), `refresh_token` (prefix `pinr`), `token_type` (`bearer`), `expires_in`, `refresh_token_expires_in`, `scope`. Refresh responses add `refresh_token_expires_at` (unix time).
- **Lifetimes:** access token 30 days (`2592000`). The refresh token is **continuous**: 60 days (`5184000`), and each refresh returns a new access token and a new refresh token, so it can be renewed indefinitely. Apps created on or after Sep 25 2025 get this by default. Older apps must send `continuous_refresh=true`. If the refresh token lapses, rerun the authorization code flow.
- **Revoke:** `POST https://api.pinterest.com/v5/oauth/token/revoke`, Basic auth, form fields `token` and an optional `token_type_hint` (ignored). This requires 2FA on the app owner's account. It returns 200 with a `null` body. Revoking an access token does not revoke its refresh token, or the reverse. Errors: `2` bad client credentials, `1201` 2FA not enabled, `285` token belongs to another app.
- An expired or invalid token returns HTTP 401 with code `2`.

## Video upload
Source: https://developers.pinterest.com/docs/work-with-organic-content-and-users/create-boards-and-pins/ , https://developers.pinterest.com/docs/api/v5/media-create/ , https://developers.pinterest.com/docs/api/v5/media-get/

1. `POST /v5/media`, body `{"media_type": "video"}`, scopes `pins:read` and `pins:write`. Returns 201 with `media_id`, `media_type`, `upload_url` (e.g. `https://pinterest-media-upload.s3-accelerate.amazonaws.com/`), and `upload_parameters`. The parameters are S3 form fields: `key`, `policy`, `x-amz-algorithm`, `x-amz-credential`, `x-amz-date`, `x-amz-security-token`, `x-amz-signature`, and `Content-Type`. Copy all of them verbatim.
2. `POST {upload_url}` as `multipart/form-data`. Send every `upload_parameters` pair as a form field, plus the `file` part (.mp4/.mov/.m4v). Send **no** Bearer header. Success is **204 No Content**. The file part name `file` is UNVERIFIED; it is the S3 convention and the docs don't name it.
3. `GET /v5/media/{media_id}` (scope `pins:read`) returns `media_id`, `media_type`, `status`. `status` is one of `registered | processing | succeeded | failed`. Poll until `succeeded`, then create the Pin.

Sandbox cannot create video Pins (https://developers.pinterest.com/docs/developer-tools/sandbox/). Whether video Pins work on Trial (creator-only) against production: UNVERIFIED.

## Create the Pin
Source: https://developers.pinterest.com/docs/api/v5/pins-create/

`POST /v5/pins`, scopes `boards:read`, `boards:write`, `pins:read`, `pins:write`, rate category `org_write`. Returns **201** with the Pin object.
```json
{ "board_id": "123", "board_section_id": null,
  "title": "...", "description": "...", "link": "https://...", "alt_text": "...",
  "media_source": { "source_type": "video_id", "media_id": "456",
                    "cover_image_url": "https://.../cover.jpg" } }
```
- The video `media_source` requires `source_type` and `media_id`. Cover options are `cover_image_url`, or `cover_image_key_frame_time` (integer seconds ≥ 0; the last frame is used if it is past the end), or `cover_image_data` + `cover_image_content_type` (`image/jpeg` or `image/png`). The guide says a valid image URL "must be provided to avoid a 400". Whether `cover_image_key_frame_time` alone avoids the 400: UNVERIFIED.
- Other optional fields: `dominant_color`, `parent_pin_id`, `is_removable` (ad-only Pin), and `ai_disclosures: {"values": ["AI_MODIFIED"|"SYNTHETIC_PERFORMER"]}`.
- After creation, `creative_type` may read `REGULAR` until processing ends, then `VIDEO`.

## Scheduling
**No.** The `POST /v5/pins` schema has no publish-time field. Scheduling must be done by your own app: store the job and call create at the chosen time. The Developer Terms allow Pin schedulers if the end user chooses each Pin. Native scheduling exists only in the Pinterest UI. Sources: https://developers.pinterest.com/docs/api/v5/pins-create/ , https://developers.pinterest.com/terms/

## Read-back and list
Source: https://developers.pinterest.com/docs/api/v5/pins-get/ , https://developers.pinterest.com/docs/api/v5/pins-list/ , https://developers.pinterest.com/docs/api/v5/boards-list_pins/

- `GET /v5/pins/{pin_id}` (optional `pin_metrics=true`) returns `id`, `created_at`, `board_id`, `board_section_id`, `board_owner.username`, `title`, `description`, `link`, `alt_text`, `dominant_color`, `creative_type`, `is_owner`, `is_standard`, `is_removable`, `has_been_promoted`, `parent_pin_id`, `ai_disclosures`, `pin_metrics`, and `media`. For a video, `media` holds `media_type: "video"`, `cover_image_url`, `duration` (ms), `width`, `height`, and `images`, any of which may be null while processing. `video_url` and `video_url_hls` are restricted to some apps. No public Pin URL field is listed; `https://www.pinterest.com/pin/{id}/` is UNVERIFIED.
- `GET /v5/pins` lists the token user's Pins. It takes `page_size` (1–250, default 25), `bookmark`, `creative_types`, `pin_filter`, `pin_type=PRIVATE`, and `include_protected_pins`.
- `GET /v5/boards/{board_id}/pins` takes `page_size`, `bookmark`, `creative_types`, and `pin_metrics`.
- Pagination: pass the response `bookmark` back until it is null. The response shape `{items, bookmark}` is UNVERIFIED against the spec.

## Limits
- **Video** (https://help.pinterest.com/en/article/review-pin-specs): MP4/M4V (web), MOV too on mobile, H.264/H.265, **4 s to 5 min**. Recommended 9:16 at 1080x1920; also 1:2, 2:3, 3:4, 4:5, 1:1. Max file size: UNVERIFIED (not on the spec page).
- **Text** (spec): `title` ≤ 100, `description` ≤ 800, `alt_text` ≤ 500, `link` ≤ 2048.
- **Account:** 2,000 boards and 200,000 Pins.
- **Rate limits** (https://developers.pinterest.com/docs/reference/rate-limits/):
  - Trial: 1,000 req/day overall, per app; `org_write` 300/day, `org_read` 1,000/day.
  - Standard: 100 req/s per user per app overall; `org_write` 100/min, `org_read` 1,000/min.
  - `pins/create` and `media/create` are `org_write`. `media/get`, `pins/get` and `pins/list` are `org_read`.
  - Headers: `x-ratelimit-limit`, `x-ratelimit-remaining`, `x-ratelimit-reset`.

## Errors
Body `{"code": <int>, "message": "<str>"}`. Codes are mostly endpoint-specific (https://developers.pinterest.com/docs/reference/error-codes/).

| Signal | Class |
|---|---|
| 429 | limit (wait for `x-ratelimit-reset`) |
| 5xx / network timeout | transient (retry with backoff) |
| 401 (code `2`, expired or invalid token) | auth (refresh, then reconnect) |
| `invalid_grant`-style failure on refresh, or refresh token past 60 days | auth (reconnect). Exact error string UNVERIFIED |
| 403 insufficient scope / `PINNER_DATA_ACCESS_DENIED` | auth (reconnect with scopes) / invalid |
| 400 (bad fields, missing cover image), 404 (board or media not found) | invalid (fail) |
| media `status: failed` | invalid (fail; re-upload once if the cause is unknown) |
| Timeout on `POST /v5/pins` with no response | uncertain (no idempotency key documented; check `GET /v5/boards/{id}/pins` before retrying) |
| media stuck in `processing` | uncertain (keep polling with a cap) |
