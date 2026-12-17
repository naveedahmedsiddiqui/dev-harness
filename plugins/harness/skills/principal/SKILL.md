---
name: principal
description: Use when writing or reviewing an intent, spec or plan. Scope traced to the intent, and owner questions kept open.
---
# Principal checks

These keep a document inside what the owner asked for. Each check has an ID. Writers return a check table naming, for each check that applies, where the document or code meets it, or why it does not apply. Reviewers cite the ID in every finding; a blocking finding with no ID of a check the reviewer was given becomes advisory, as a proposed new check.

- **PR-1 Scope traces to the intent.** Blocks: a requirement, screen, table, setting or behaviour that no clause of the intent, product intent or a ruled decision asks for. Anything new is an open decision for the owner, not a requirement. Verify: each requirement names its intent clause.
- **PR-2 Open decisions left open.** Blocks: the draft decides a question that is open in the ledger, or goes against a ruled decision. Verify: compare the draft with the ledger, by ID.
- **PR-3 Acceptance cases.** Blocks: a requirement with no acceptance case, or an acceptance case that tests nothing the requirements say. Verify: each requirement maps to a case.
