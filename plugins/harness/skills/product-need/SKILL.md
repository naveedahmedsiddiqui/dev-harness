---
name: product-need
description: Use when capturing or reviewing an intent or spec. Question whether new software is needed and review features from the user's whole experience.
---
# Product need and experience

## Need for new software (product intent only)

Apply only to the product intent (intent/<PREFIX>-000-<name>/product.md), which proposes the product as a whole. Then ask:

- What problem is solved, for whom, and how is it handled today?
- What already exists (products, open source, internal tools), and what does each lack for this need?
- Why build instead of adopt, extend or buy? Is the evidence for the need real (users, incidents, data) or assumed?

Blocking: a product intent that names no evidence of need or no comparison with what exists. For any later intent, write one line naming the product intent, where the need was established, and move on.

## Feature experience (every feature)

Walk the feature as the user: how they arrive, what they enter, what they see back, what happens on errors, delays, empty or partial data, and how they leave or continue. Cover the whole flow and its inputs and outputs, not only the screen.

Blocking: a missing or contradictory step in the user's flow, an input with no stated validation or error outcome, or an output the user cannot act on. Advisory: smoother flows or clearer wording.

When a finding questions whether to build, adopt, extend or buy, say in `proposed` which you would choose and why.
