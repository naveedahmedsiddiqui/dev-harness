---
name: product-need
description: Use when capturing or reviewing an intent or spec. Question whether new software is needed and review features from the user's whole experience.
---
# Product need and experience

When a finding questions whether to build, adopt, extend or buy, say in `proposed` which you would choose and why. Each check has an ID. Writers return a check table naming, for each check that applies, where the document or code meets it, or why it does not apply. Reviewers cite the ID in every finding; a blocking finding with no ID of a check the reviewer was given becomes advisory, as a proposed new check. Reviewers also get reference.md, the reasoning behind each check; apply it when a check needs judgment.

- **PN-1 Need for new software.** Blocks: a product intent that names no evidence of need or no comparison with what exists. For any later intent: one line naming the product intent, then skip. Verify: problem, users, today's handling, what exists, why build.
- **PN-2 Complete user flow.** Blocks: a missing or contradictory step in the user's flow: arrival, input, output, errors, delays, empty or partial data, leaving or continuing. Verify: walk the feature as the user.
- **PN-3 Inputs validated.** Blocks: an input with no stated validation or error outcome. Verify: each input names its rule and its message.
- **PN-4 Outputs actionable.** Blocks: an output the user cannot act on. Verify: each output names what the user does next.
