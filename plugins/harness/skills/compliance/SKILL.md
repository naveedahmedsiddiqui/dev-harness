---
name: compliance
description: Use when writing a spec, reviewing a change, or preparing a release.
---
# Compliance

Keep the record traceable. Each check has an ID. Writers return a check table naming, for each check that applies, where the document or code meets it, or why it does not apply. Reviewers cite the ID in every finding; a blocking finding with no ID of a check the reviewer was given becomes advisory, as a proposed new check.

- **CO-1 Traceable record.** Blocks: a change with no link to its change ID, approved spec, plan, PR and evidence. Verify: the links are present.
- **CO-2 Samples labelled.** Blocks: a sample approval, scan or eval presented as a real one. Verify: every approval and evidence claim.
- **CO-3 Policy questions escalated.** Blocks: never on its own: an unresolved policy question goes in decisions_needed for the named owner. Verify: the ledger has it.
