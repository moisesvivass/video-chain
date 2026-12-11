# YouTube

YouTube Data API v3. Researched 2026-12-08 from official Google sources only. Anything marked **UNVERIFIED** could not be confirmed on an official page.

**Two 2026 changes that matter most:**
1. Since **Nov 2, 2026**, uploads from unverified API projects are **no longer locked to private**.
2. Since **Jun 1, 2026**, `videos.insert` has its own quota bucket: **1 unit per call, 100 calls/day**.

## Developer setup (step by step, for a semi-technical person)
Sources: https://developers.google.com/youtube/v3/getting-started · https://developers.google.com/workspace/guides/configure-oauth-consent · https://developers.google.com/identity/protocols/oauth2/native-app · https://support.google.com/cloud/answer/15549945

1. Sign in to https://console.cloud.google.com/ with the Google account that owns the channel. Create a project with the project picker, then **New project**. (The exact picker labels are UNVERIFIED.)
2. Enable the API: open **APIs & Services > Library**, search "YouTube Data API v3", then click **Enable**. The getting-started page names the "Enabled APIs page" and the "API Library"; the menu path is UNVERIFIED.
3. Set up the consent screen: **Menu > Google Auth platform > Branding**, then **Get Started**.
   - App Information: enter the **App name** and the **User support email**, then **Next**.
   - **Audience**: choose **External**, then **Next**.
   - **Contact Information**: enter an email, then **Next**.
   - **Finish**: tick the agreement, then **Continue** and **Create**.
4. Add scopes: **Data Access > Add or Remove Scopes**, select the scopes listed under Auth below, then **Save**.
5. Add test users: **Audience > Test users > Add users**, enter the channel owner's email, then **Save**.
6. Testing or Production, set on the **Audience** page:
   - **Testing**: up to 100 test users. Users see an "unverified app" warning, and authorizations expire **7 days** after consent.
   - **Publish app** switches the app to **In production**. Any account can then authorize it. With unverified sensitive scopes, users still see the warning, and there is a lifetime cap of 100 users.
   - For a single-owner tool, Production plus the unverified warning avoids the weekly re-consent. An earlier private chain by the same builder connected a channel outside Workspace this way (External, In production, Desktop client) and kept its refresh token. **Proven on Dec 9 2026 with this chain:** a test channel outside Workspace, External + In production + Desktop client, connected over `http://localhost:8765/callback` and uploaded a private video end to end (connect, approve, upload, processing, published, read-back verified).
7. Create the client: on the Clients page (https://console.developers.google.com/auth/clients), click **Create client**, choose **Desktop app**, enter a **Name**, then **Create**. Download or copy the client ID and secret. A desktop client is a public client, and Google says it "cannot keep secrets confidential".

## Auth
Sources: https://developers.google.com/identity/protocols/oauth2/native-app · https://developers.google.com/identity/protocols/oauth2 · scope lists on each method page

- Authorization endpoint: `https://accounts.google.com/o/oauth2/v2/auth`
  - Parameters: `client_id`, `redirect_uri`, `response_type=code`, `scope` (space-separated), `state`, `code_challenge`, `code_challenge_method=S256`
  - Google says "Always use PKCE". The verifier is 43–128 characters.
- Token endpoint: `https://oauth2.googleapis.com/token` (POST, form-encoded). Exchange the code with `code_verifier`, and use the same endpoint to refresh. `client_secret` is optional for installed apps.
  - Refresh tokens are always returned for installed apps. Adding `access_type=offline` does no harm; this page does not mention it.
- Loopback redirect: `http://127.0.0.1:<port>` or `http://[::1]:<port>`, on a random free port. `localhost` works but may trip firewalls. The chain uses `http://localhost:8765/callback`, the form that already worked in practice with a Desktop client.
- `prompt=consent` with `access_type=offline` makes Google return a refresh token on every authorization; without `prompt=consent`, a repeat authorization returns none.
- Minimal scopes:
  - Upload only: `https://www.googleapis.com/auth/youtube.upload`
  - Upload plus read-back with `videos.list`: add `https://www.googleapis.com/auth/youtube.readonly`. `videos.list` accepts `youtube`, `youtube.readonly`, `youtube.force-ssl` or `youtubepartner`, but not `youtube.upload`.
  - List own uploads (`channels.list mine=true`, `playlistItems.list`): `https://www.googleapis.com/auth/youtube.readonly`
  - One scope that covers everything: `https://www.googleapis.com/auth/youtube`
- Refresh token lifetime:
  - **Testing** status with External user type: the refresh token expires in **7 days**. The only exception is apps that request just name, email or profile.
  - In any status, a refresh token also dies after **6 months unused**, if the user revokes access, or when the limit of 100 refresh tokens per account per client ID is exceeded (the oldest is dropped).
- Revocation: `POST https://oauth2.googleapis.com/revoke?token=<access_or_refresh_token>` returns 200 on success and 400 on error. Revoking an access token also revokes its refresh token.

## Upload
Sources: https://developers.google.com/youtube/v3/guides/using_resumable_upload_protocol · https://developers.google.com/youtube/v3/docs/videos/insert

1. **Initiate** the session:
   - `POST https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status`
   - `notifySubscribers=false` is optional; the default is `true`.
   - The current reference host is `youtube.googleapis.com`; the guide uses `www.googleapis.com`.
   - Headers: `Authorization: Bearer <token>`, `Content-Type: application/json; charset=UTF-8`, `Content-Length: <body bytes>`, `X-Upload-Content-Length: <file bytes>`, `X-Upload-Content-Type: video/*` (or `application/octet-stream`).
   - Body:
     ```json
     {"snippet":{"title":"...","description":"...","tags":["..."],"categoryId":"22"},
      "status":{"privacyStatus":"private","publishAt":"2026-12-20T15:00:00Z",
                "selfDeclaredMadeForKids":false,"containsSyntheticMedia":false}}
     ```
   - Every part in the body must be listed in `part`.
   - Since Nov 16, 2026, `paidProductPlacementDetails.hasPaidProductPlacement` no longer defaults to false. Send it explicitly, with `paidProductPlacementDetails` added to `part`.
2. **Session URI**: the server answers `200 OK` with the session URI in the `Location` header.
3. **Upload**: `PUT <session URI>` with `Content-Length` and `Content-Type` matching the X-Upload values and the bytes as the body.
   - To upload in chunks, add `Content-Range: bytes 0-524287/<total>`.
   - Each chunk must be a multiple of 256 KB and all chunks the same size, except the last.
4. **Status after an interruption**: `PUT <session URI>` with `Content-Length: 0` and `Content-Range: bytes */<total>`.
   - `308 Resume Incomplete` with `Range: bytes=0-N` means you resume from N+1. No `Range` header means start from 0. Honor `Retry-After`.
   - A completed upload returns its original final response.
   - `404` means the session expired. The chain treats it as uncertain, not as a reason to start again: the
     session may have finished before the run that held it died, and a new one would post the video twice.
5. **Video id**: `201 Created` arrives on the final (or only) PUT, with the `video` resource in the body. Read `id` from it.
6. **Retries**: retry with exponential backoff on no response, 500, 502, 503 and 504. Any other 4xx or 5xx is permanent.

## Visibility and scheduling
Source: https://developers.google.com/youtube/v3/docs/videos · https://developers.google.com/youtube/v3/revision_history

- `status.privacyStatus`: `public` | `unlisted` | `private`. If omitted, it defaults to `public`, though account settings can override that.
- `status.publishAt`: ISO 8601 date-time.
  - It can be set **only if `privacyStatus` is `private`** and the video has never been published.
  - On `videos.update`, you must re-send `privacyStatus: private` along with it.
  - A time in the past publishes the video immediately.
- Unverified-project lock:
  - The July 28, 2020 rule was that uploads from unverified projects created after that date "will be restricted to private viewing mode".
  - It was lifted on **Nov 2, 2026**: uploads are "no longer restricted to private viewing mode". No audit is needed for visibility.
  - Quota increases still use the Quota Extension / audit form: https://support.google.com/youtube/contact/yt_api_form

## Shorts
Sources: https://support.google.com/youtube/answer/15424877 · https://developers.google.com/youtube/v3/docs/videos/insert

- There is **no Shorts flag** in `videos.insert` or in the `video` resource; none was found on any official page.
- YouTube classifies a video as a Short by its file: **up to 3 minutes** long, with a **square or vertical** aspect ratio. This applies to uploads after Oct 15, 2024.
- A `#Shorts` hashtag is not mentioned as a requirement (UNVERIFIED).
- Seen in practice (Dec 9 2026): an 8-second 1080x1920 upload with no hashtag became a Short on its own (Studio shows a `youtube.com/shorts/` link).
- A Short over 1 minute with an active Content ID claim is blocked globally.
- Custom thumbnails for Shorts are allowed via `thumbnails.set` after processing (Nov 3, 2026).

## Read-back
Source: https://developers.google.com/youtube/v3/docs/videos · https://developers.google.com/youtube/v3/docs/videos/list

Request: `GET https://youtube.googleapis.com/youtube/v3/videos?id=<id>&part=snippet,status,contentDetails,processingDetails`. Up to 50 ids per request.

| Field | Availability |
|---|---|
| `snippet.title`, `snippet.description` | Immediately; echoed in the insert response |
| `status.privacyStatus`, `status.publishAt` | Immediately |
| `status.uploadStatus` | Values: `uploaded`, `processed`, `failed`, `rejected`, `deleted` |
| `processingDetails.processingStatus` | Owner-only. Values: `processing`, `succeeded`, `failed`, `terminated` (its details are no longer available: not a failure, so `uploadStatus` is read first). Also `processingProgress.{partsTotal,partsProcessed,timeLeftMs}` and `processingFailureReason` (`uploadFailed`, `transcodeFailed`, `streamingFailed`, `other`) |
| `contentDetails.duration` | ISO 8601 (`PT#M#S`). When it is filled after upload is UNVERIFIED; presumably after processing |
| `fileDetails` | Owner-only. Full data once `processingDetails.fileDetailsAvailability = available`; includes `videoStreams[].aspectRatio`, `durationMs` |

`fileDetails`, `processingDetails` and `suggestions` cannot be requested on `insert` (400 `unexpectedPart`). Reading them as a non-owner returns 403 `forbidden`.

`status.containsSyntheticMedia` is not returned by `videos.list`.

## Limits
Sources: https://developers.google.com/youtube/v3/determine_quota_cost · https://developers.google.com/youtube/v3/getting-started · https://support.google.com/youtube/answer/71673 · https://support.google.com/youtube/troubleshooter/2888402

- Quota:
  - `videos.insert`: **1 unit in its own bucket, 100 calls/day**. The insert page also states 100 per minute per project.
  - `videos.list`: 1 unit. `playlistItems.list`: 1. `channels.list`: 1. `thumbnails.set`: 50. These draw on the shared **10,000 units/day**.
  - Quotas reset at midnight Pacific Time.
- File size: 256 GiB through the API (413 `uploadTooLarge`). Help Center: 256 GB or 12 hours, whichever is less.
- Duration: 15 minutes by default until the account is phone-verified, 12 hours after that.
- Text limits:
  - Title: 100 characters, no `<` or `>`.
  - Description: 5,000 characters (the docs say characters, not bytes), no `<` or `>`.
  - Tags: 500 characters in total.
- MIME and formats:
  - MIME: `video/*` or `application/octet-stream`.
  - Formats: MOV, MPEG-1, MPEG-2, MPEG-4, MP4, MPG, AVI, WMV, MPEGPS, FLV, 3GPP, WebM, DNxHR, ProRes, CineForm, HEVC.
  - Recommended: MP4 with H.264 and AAC.
- `uploadLimitExceeded` is a separate per-channel daily cap; its number is UNVERIFIED.

## Errors
Source: https://developers.google.com/youtube/v3/docs/errors

| HTTP | reason | Class |
|---|---|---|
| 500/502/503/504, `backendError`, no response | — | transient (retry with backoff) |
| 409 | `conflict` (update) | transient |
| 403 | `quotaExceeded` | limit (wait for the midnight PT reset) |
| 403 | `rateLimitExceeded`, `userRateLimitExceeded` | limit (back off) |
| 400 | `uploadLimitExceeded` | limit (channel daily cap; wait about 24h) |
| 401 | `authError`, `expired`, `required` | auth (refresh, then reconnect) |
| 400 | `invalid_grant` on token refresh (OAuth) | auth (reconnect); exact token-error behavior UNVERIFIED |
| 403 | `forbidden` (not authorized, or uploads paused for channel security) | auth/uncertain (reconnect once, then fail) |
| 400 | `invalidTitle`, `invalidDescription`, `invalidTags`, `invalidCategoryId`, `invalidPublishAt`, `invalidVideoMetadata`, `invalidRecordingDetails`, `defaultLanguageNotSet`, `badRequest`, `unexpectedPart`, `required`, `invalid` | invalid (fail) |
| 403 | `forbiddenPrivacySetting`, `forbiddenLicenseSetting` | invalid |
| 413 | `uploadTooLarge` | invalid |
| 404 | session URI expired (resumable) | uncertain: the session may have completed before its answer was saved; reconcile, then a person decides |
| 501 | `notImplemented` | invalid |
| Timeout after the final chunk, with no 201 | — | uncertain: query status with `bytes */total`, then check the uploads playlist before re-uploading |

## The channel's name
Source: https://developers.google.com/youtube/v3/docs/channels

`GET /youtube/v3/channels?part=snippet&mine=true` (1 unit, scope `youtube.readonly`): `items[0].snippet.title` and
`snippet.customUrl` (the handle, with its `@`). Confirmed on a real channel on Dec 11 2026. The review screen and
`connect` use it, so the person sees the channel they signed in to.

## List own uploads (for a back catalog)
Sources: https://developers.google.com/youtube/v3/docs/channels/list · https://developers.google.com/youtube/v3/docs/playlistItems/list · https://developers.google.com/youtube/v3/docs/playlistItems

1. Get the uploads playlist id: `GET https://youtube.googleapis.com/youtube/v3/channels?part=contentDetails&mine=true`. The id is at `items[0].contentDetails.relatedPlaylists.uploads`; that exact path is inferred because the page only says "such as uploads".
2. Page through it: `GET https://youtube.googleapis.com/youtube/v3/playlistItems?part=snippet,contentDetails,status&playlistId=<uploads>&maxResults=50&pageToken=<token>`.
   - `maxResults` is 0–50 (default 5).
   - Stop when `nextPageToken` is absent. `pageInfo.totalResults` gives the count.
3. Item fields:
   - `snippet`: `publishedAt` (when the item was added to the playlist), `title`, `description`, `thumbnails`, `position`, `resourceId.videoId`, `videoOwnerChannelId`.
   - `contentDetails`: `videoId`, `videoPublishedAt` (when the video was published).
   - `status.privacyStatus`.
4. Batch the ids, 50 per call, into `videos.list` to get `duration` and `status`.
5. Whether private and scheduled videos appear when listing as the owner is UNVERIFIED.
