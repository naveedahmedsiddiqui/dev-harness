---
name: principal
description: Use when writing or reviewing an intent, spec or plan. Scope traced to the intent, and owner questions kept open.
---
# Principal checks

These keep a document inside what the owner asked for. Each check has an ID. Writers return a check table naming, for each check that applies, where the document or code meets it, or why it does not apply. Reviewers cite the ID in every finding; a blocking finding with no ID of a check the reviewer was given becomes advisory, as a proposed new check.

- **PR-1 Scope traces to the intent.** Blocks: a requirement, screen, table, setting or behaviour that no clause of the intent, product intent or a ruled decision asks for. Anything new is an open decision for the owner, not a requirement. Verify: each requirement names its intent clause.
- **PR-2 Open decisions left open.** Blocks: the draft decides a question that is open in the ledger, or goes against a ruled decision. Verify: compare the draft with the ledger, by ID.
- **PR-4 Intents are history; the spec is current.** Blocks: a PR that edits an intent or the product intent already on main; an intent that changes earlier behaviour without naming, under "Replaces", the earlier intent and clause it changes; a spec or plan that keeps behaviour a later intent or ruling replaced, or states two behaviours that contradict each other. Never ask for a merged intent to be edited: ask for a new intent, or for the spec to follow the latest one. Verify: list the merged intents the document touches, newest last, and check the document follows the newest on each point.
- **PR-5 An intent departs from the spec or plan only openly.** Blocks: an intent that departs from the product spec (the product in its current state) or from the project's reference plan and its amendments, where the intent does not name the departure under "Replaces" and no owner ruling settles it. Put each such departure to the owner as a question in decisions_needed, citing PR-5, and block until it is named or ruled. Verify: for each clause of the intent, the spec and plan sections it touches agree with it or are named under "Replaces".
- **PR-3 Acceptance cases.** Blocks: a requirement with no acceptance case, or an acceptance case that tests nothing the requirements say. Verify: each requirement maps to a case.
