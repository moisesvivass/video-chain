# 0004: A person approves every post

**Context.** The chain is meant to be driven by coding agents as well as people. An agent that can approve
can publish something the person never saw.

**Decision.** `approve` requires an interactive terminal and a code typed back, with no flag or setting to
skip it. The approval is bound to a digest of exactly what was shown; any later change voids it.

**Cost.** Every post needs a person at the keyboard once. Batch approval of many posts is deliberately not
offered.
