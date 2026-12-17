---
name: security-standards
description: Use when modifying endpoints, UI rendering, or data access. The project's own security skill adds its specifics.
---
# Security standards

The project's own security skill adds checks of its own. Each check has an ID. Writers return a check table naming, for each check that applies, where the document or code meets it, or why it does not apply. Reviewers cite the ID in every finding; a blocking finding with no ID of a check the reviewer was given becomes advisory, as a proposed new check.

- **SEC-1 Untrusted values shown as text.** Blocks: untrusted values rendered as HTML instead of text (for example textContent). Verify: every place user or external data is shown.
- **SEC-2 Identifiers validated.** Blocks: unknown or malformed identifiers accepted. Verify: each identifier input.
- **SEC-3 No customer payloads in logs.** Blocks: a log line with a customer payload. Verify: each log line.
- **SEC-4 Authenticated, ownership-checked access.** Blocks: production access that is not authenticated, or data access without an ownership or permission check. Verify: each endpoint names its authentication and check.
