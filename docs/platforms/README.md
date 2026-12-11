# Platform reference sheets

One page per platform, written from the official developer documentation (December 2026). The adapters
are coded from these pages. Anything marked **UNVERIFIED** could not be confirmed in the docs and must be
checked against a real call before relying on it.

| Platform | Schedules through its API | Uploads a local file | Visibility limit without review |
|---|---|---|---|
| [YouTube](youtube.md) | Yes (`publishAt`, private only until then) | Yes (resumable) | None since Nov 2 2026 |
| [Instagram](instagram.md) | No | Only with Facebook Login for Business; Instagram Login needs a public URL | None for your own account |
| [Facebook Pages](facebook.md) | Yes (10 min to 29 days ahead for Reels) | Yes (rupload) | None for your own Page |
| [TikTok](tiktok.md) | No | Yes (chunked) | Private only (`SELF_ONLY`) until the app is audited |
| [Pinterest](pinterest.md) | No | Yes (to a signed S3 URL) | Trial access: Pins visible only to you |

What each network would ask before one app could serve other people: [going-public.md](going-public.md).
