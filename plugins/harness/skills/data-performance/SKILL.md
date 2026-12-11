---
name: data-performance
description: Use when writing or reviewing a plan or code. Algorithmic cost, query and index design, and safe database changes.
---
# Data and performance review

## Code

Avoid nested loops unless they are necessary. Keep runtime linear or O(log n) in the input size, using indexes, maps or sets instead of repeated scans. Do not assume low usage stays low: size for growth. Blocking: quadratic or worse work over unbounded or user-controlled input on a request path, with no stated bound.

## Queries

Write queries optimised from the start, with the indexes they need named and created in the same change. Check every changed query against existing indexes. Changing column order, parameter count or predicate shape can stop a query from using an index. When that happens, fix the query or add the index. Blocking: a new or changed query on a large or growing table with no supporting index, or a change that silently loses an existing index.

## Database changes

Keep schema changes backward compatible so the application and database can roll out on separate cadences. Use expand then migrate then contract: add before use, and remove only after no deployed version reads it. Call out explicitly any operation that can lock or rewrite a table, such as adding a non-null column with a default on some engines, building an index without a concurrent option, or changing a column type, together with its mitigation. Blocking: a breaking schema change shipped with the code that needs it, or a locking operation not called out.
