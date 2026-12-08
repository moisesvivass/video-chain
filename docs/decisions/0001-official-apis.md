# 0001: Official APIs, not browser automation

**Context.** Publishing could be done by driving each app in a browser with the person's session. That
needs no developer apps, but it breaks whenever a page changes, can trip anti-automation checks, and
puts a logged-in browser under an agent's control.

**Decision.** Publish only through each platform's official API, with developer apps the person creates.

**Cost.** Setup is slower: one developer app per platform, and some limits until an app is reviewed
(TikTok posts stay private until its audit; Pinterest trial Pins are visible only to you). The setup guides
in `docs/setup/` exist to make that one-time cost manageable.
