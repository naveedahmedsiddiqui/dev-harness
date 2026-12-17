---
name: ui-standards
description: Use when designing, implementing or checking a user interface.
---
# UI standards

Apply to every screen and form the change adds or alters. Each check has an ID. Writers return a check table naming, for each check that applies, where the document or code meets it, or why it does not apply. Reviewers cite the ID in every finding; a blocking finding with no ID of a check the reviewer was given becomes advisory, as a proposed new check.

- **UI-1 Visible labels.** Blocks: an input without a visible label. Verify: each input.
- **UI-2 Keyboard submission.** Blocks: a form that cannot be submitted with the keyboard. Verify: each form.
- **UI-3 Loading state.** Blocks: a request with no loading state. Verify: each request the screen makes.
- **UI-4 Accessible status and errors.** Blocks: a status or error message that assistive technology cannot read. Verify: each message.
- **UI-5 Stale results cleared.** Blocks: stale results left on screen when a request fails. Verify: each failure path.
