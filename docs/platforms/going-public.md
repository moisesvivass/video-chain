# What it would take to open video-chain to the public

Today each person brings their own developer apps ([decision 0005](../decisions/0005-bring-your-own-apps.md)), so
nobody else's review is needed. This page records what each network asks before one app may serve people who are
not its owner, in case video-chain ever becomes a shared service. Researched on Dec 11 2026 from each network's
official pages; anything marked UNVERIFIED could not be confirmed there. Nothing on this page is built or applied
for.

## In short

| | YouTube (Google) | Instagram (Meta) | TikTok |
|---|---|---|---|
| Who may own the app | A person | A verified business | A person, though TikTok recommends an organization |
| Review | Sensitive-scope verification, and a YouTube audit for more than 100 uploads a day | App Review per permission, after Business Verification | App review, then the Content Posting audit |
| Website | Public home page and privacy policy on a domain you verified | Privacy policy and a data deletion URL or callback | A "fully developed" public site with Terms and Privacy in sight |
| Demo | English, unlisted YouTube video showing the consent screen with the client ID in the address bar | English screencast at 1080p, no audio, per permission | 1 to 5 videos of the real flow, up to 50 MB each |
| Biggest risk | Brand and home page checks that stall without an email | Reviewers must be able to run a local app | TikTok refuses apps for personal use |

## YouTube

- `youtube.upload` and `youtube.readonly` are very likely sensitive scopes, not restricted (UNVERIFIED in the
  official text; the project's Data Access page in Google Cloud shows each scope's category).
- Without verification, an app shows the unverified screen and takes at most 100 new users in total
  ([Google](https://support.google.com/cloud/answer/7454865)). An app used only by its owner can use Personal mode
  ([Google](https://support.google.com/cloud/answer/13464323)).
- Verification ([Google](https://developers.google.com/identity/protocols/oauth2/production-readiness/sensitive-scope-verification)):
  the domain verified in Search Console, a home page that says what the app does and links the privacy policy on
  the same domain, Verify Branding, a justification per scope, and the demo video. Google says it can take up to 10
  days.
- YouTube's own rules ([Developer Policies](https://developers.google.com/youtube/terms/developer-policies)): link
  the YouTube Terms of Service and the Google Privacy Policy, explain how to revoke access, revoke inside the app,
  delete data after revocation, and get express consent before each upload. The approval page already asks for
  that consent.
- Quota: 100 `videos.insert` calls a day per project since Jun 1 2026
  ([revision history](https://developers.google.com/youtube/v3/revision_history)). One shared project would share
  them across everyone, so it would need the
  [audit and quota extension](https://developers.google.com/youtube/v3/guides/quota_and_compliance_audits).
- A desktop client may carry its client secret in its code: Google says it "is obviously not treated as a secret"
  ([Google](https://developers.google.com/identity/protocols/oauth2)).

## Instagram

- The owner and people with a role on the app (testers) need no review
  ([Meta](https://developers.facebook.com/docs/instagram-platform/app-review)).
- Anyone else needs Advanced Access, which needs App Review and Business Verification
  ([Meta](https://developers.facebook.com/docs/instagram-platform/overview)). Verification is done by an admin of a
  business portfolio and needs a registered business; which documents Canada accepts is UNVERIFIED.
- App Review asks per permission for a description, a screencast of the whole flow, at least one successful call in
  the last 30 days, a privacy policy, a 1024 px icon and a data deletion URL or callback
  ([submission guide](https://developers.facebook.com/docs/resp-plat-initiatives/individual-processes/app-review/submission-guide)).
  A decision usually comes within a week.
- A Live app cannot use an `http://localhost` redirect
  ([Meta](https://developers.facebook.com/blog/post/2018/06/08/enforce-https-facebook-login/)): it would need an
  HTTPS page that hands the sign-in back to the computer.
- Instagram Login without a Facebook Page is no easier, and it cannot upload a file from the computer: the video
  must be on a public server ([Meta](https://developers.facebook.com/docs/instagram-platform/content-publishing)).

## TikTok

- App review ([guidelines](https://developers.tiktok.com/doc/app-review-guidelines)): the name must match the
  website, the app cannot be for private or personal use, the website must be public and complete with Terms and
  Privacy in sight, and those addresses must be verified.
- The Content Posting audit lifts the private-only limit. Its
  [content sharing guidelines](https://developers.tiktok.com/doc/content-sharing-guidelines) set the posting page:
  the account's name, privacy chosen by the person with no default, comment, duet and stitch off by default (and
  greyed out when the creator turned them off), a commercial content disclosure, the consent line above the button,
  and a preview. They also say a `client_secret` must not be shipped in open-source code.
- TikTok refuses "a utility tool to help upload contents to the account(s) you or your team manages". In October
  2026 its support refused a self-hosted app of another open-source scheduler for that reason (non-official report:
  [postiz-app#1563](https://github.com/gitroomhq/postiz-app/issues/1563)).
- Without the audit, a draft sent to the TikTok app works today, from an account that stays public: see
  [docs/setup/tiktok.md](../setup/tiktok.md).

## What it would mean for video-chain

One shared app per network, owned by one developer, which people connect to by signing in. The client secrets of
Meta and TikTok would have to stay on a small server that does the sign-in exchange, and the project would need a
domain, a website, a registered business for Meta, and a new decision record replacing 0005.
