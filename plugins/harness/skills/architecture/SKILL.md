---
name: architecture
description: Use when writing or reviewing a spec or plan. Technology choices, web, mobile, databases, design consistency and distributed design.
---
# Architecture review

Apply the checks that match what the change touches. Recorded project constraints (CLAUDE.md, an approved intent or spec, a ruled decision) take precedence; a conflict with them is a question for the owner. Each check has an ID. Writers return a check table naming, for each check that applies, where the document or code meets it, or why it does not apply. Reviewers cite the ID in every finding; a blocking finding with no ID of a check the reviewer was given becomes advisory, as a proposed new check. Reviewers also get reference.md, the reasoning behind each check; apply it when a check needs judgment.

- **AR-1 Technology choices weighed.** Blocks: a new framework, language, service, data store or major library chosen with no alternatives considered. Applies to the product intent and to architecture-level changes only; otherwise cite the product intent. Verify: the document names the options, their trade-offs and why this one.
- **AR-2 Web tests stated.** Blocks: new endpoints or screens with no stated tests across the layers used (unit, integration, contract, end-to-end, accessibility). Verify: each endpoint and screen maps to tests.
- **AR-3 One mobile codebase with parity tests.** Blocks: separate per-platform implementations without a ruling, or no iOS/Android parity and screen-size tests. Verify: the mobile stack and its test plan.
- **AR-4 Storage fits access patterns.** Blocks: storage chosen without stated access patterns, or data access spread through business code instead of a data access layer. Verify: access patterns written down; one data access layer.
- **AR-5 No contradictions or unverified load-bearing assumptions.** Blocks: a contradiction between requirements, design, contracts or existing behaviour, or a load-bearing assumption with no stated verification. Verify: list each assumption and how it is verified.
- **AR-6 Concurrency and scale.** Blocks: an unhandled race, lost update, duplicate or out-of-order processing, a single shared bottleneck on a hot path, or a design that scales only vertically. Verify: every write path names its concurrency rule and test.
