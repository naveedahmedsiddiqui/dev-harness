---
name: data-performance
description: Use when writing or reviewing a plan or code. Algorithmic cost, query and index design, and safe database changes.
---
# Data and performance review

Size for growth: do not assume low usage stays low. Each check has an ID. Writers return a check table naming, for each check that applies, where the document or code meets it, or why it does not apply. Reviewers cite the ID in every finding; a blocking finding with no ID of a check the reviewer was given becomes advisory, as a proposed new check. Reviewers also get reference.md, the reasoning behind each check; apply it when a check needs judgment.

- **DP-1 Algorithmic cost.** Blocks: quadratic or worse work over unbounded or user-controlled input on a request path, with no stated bound. Verify: loops over input; prefer maps, sets and indexes.
- **DP-2 Queries have their indexes.** Blocks: a new or changed query on a large or growing table with no supporting index, or a change that silently loses an existing index. Verify: each query against the indexes, created in the same change.
- **DP-3 Backward-compatible schema changes.** Blocks: a breaking schema change shipped with the code that needs it; use expand, migrate, contract. Verify: old and new code both work against each migration step.
- **DP-4 Locking operations called out.** Blocks: an operation that can lock or rewrite a table (non-null column with default on some engines, non-concurrent index build, column type change) not called out with its mitigation. Verify: each migration statement.
