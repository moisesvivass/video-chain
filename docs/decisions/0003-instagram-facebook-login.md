# 0003: Instagram through Facebook Login for Business

**Context.** Instagram's API has two login paths. With Instagram Login, a video must be at a public URL
for Instagram to fetch it, so a local file would need to be hosted somewhere first. With Facebook Login
for Business, the file can be uploaded directly (resumable upload to `rupload.facebook.com`).

**Decision.** Use Facebook Login for Business: the Instagram professional account is linked to a Facebook
Page, and one Meta app serves both Instagram and the Facebook Page.

**Cost.** The person needs a Facebook Page linked to their Instagram account. In exchange there is no file
hosting, no public URL, and one connection covers two platforms.
