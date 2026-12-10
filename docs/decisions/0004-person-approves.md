# 0004: A person approves every post

**Superseded by [0006](0006-approval-in-chat-or-browser.md) on Dec 10 2026.** A person still approves every
post; 0006 adds the approval card and the approval page beside the terminal. The text below is kept as it
was decided.

**Context.** The chain is meant to be driven by coding agents as well as people. An agent that can approve
can publish something the person never saw.

**Decision.** `approve` requires an interactive terminal and a code typed back, with no flag or setting to
skip it. The approval is bound to a digest of exactly what was shown; any later change voids it.

**Cost.** Every post needs a person at the keyboard once. Batch approval of many posts is deliberately not
offered.
