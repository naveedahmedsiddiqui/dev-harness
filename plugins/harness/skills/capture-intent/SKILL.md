---
name: capture-intent
description: Use when capturing a new feature or incident-derived change.
---
# Capture Intent

For the project's first intent, use this plugin's templates/product.md and save it as intent/<PREFIX>-000-<name>/product.md. It covers the whole product: Category from config/categories.json, the exact Sector, use cases, users, need, existing solutions and technology choices. Every later intent depends on it.

For any later intent, use this plugin's templates/intent.md and save it as intent/<PREFIX>-NNN-<name>/intent.md with the next free number. Capture the problem, outcome, scope, constraints, and unanswered questions. Ask the originator to correct it. Apply the product-need skill. Check the request against the ethics skill and record any concern as an open question for the owner. Do not invent an approval, and add no status or approval line: the owner's approval and merge of the PR is the approval.

Intents are an append-only history. Never edit an intent or the product intent once it is on main, not even to fix a contradiction, answer one of its questions or record a ruling. Capture every change, including one that reverses or conflicts with an earlier intent, as a new intent, and fill in its "Replaces" section: each earlier intent and clause it changes, and the new behaviour. Read every merged intent and the spec first, so the new intent says what it changes. The product spec, spec/spec.md, not the intents, carries the combined result: the design step updates it once the intent merges.
