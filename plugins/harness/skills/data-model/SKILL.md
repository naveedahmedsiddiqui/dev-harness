---
name: data-model
description: Use when writing or reviewing a spec, plan or code change that stores data. Entity coverage, schema fit, columns, types, constraints, keys and relations, checked against the product and the change.
---
# Data model review

Check the data model (the ERD, table definitions, migrations) against what the product and the change need, not only against normalization rules. Read the product intent, the change's intent, any build or product plan the documents cite, and the spec, plan or diff under review. Recorded project constraints (CLAUDE.md, an approved intent or spec, an owner ruling) take precedence: raise a conflict with them as an owner question, not a failure. Skip this skill, and say so, when the change stores no data.

## Entity coverage

List every entity the upstream documents name: the things the product records, tracks, approves, attaches, reports on or notifies about, including people, roles, lookups, history and audit. For each, give the table that holds it, or the documented reason it has none (for example, created by a later intent, which must be named). Put this list in the report's notes as a table: entity, source (document and section), table, covered or not. Blocking: an entity the change needs with no table and no reason, or a table for something no document asks for.

## Schema fit

Decide what schema the product needs from its characteristics, then compare. Consider: how data is read and written and how much of it there is; workflow states and their transitions; who may change what; history, audit and retention; reporting and export; configurable or per-type fields; languages; money and quantities; personal data. Judge the design choices against these: one table per kind or a shared supertype; columns or a document (JSON) column for configurable fields; status columns or deletion; lookup tables or fixed value lists; history tables or audit rows. Normalize to third normal form, and require each exception to be stated with its reason. Blocking: a design that cannot hold a stated business rule or workflow, data that can contradict itself (the same fact stored twice with no rule keeping them in step), or a choice that rules out a stated need such as audit, reporting or retention.

## Columns

For every table the change creates or alters, check each column against the documents:

- Data type: the narrowest standard type that fits the stated values, such as whole-unit integer money, timestamps with time zone for moments, dates for calendar days, text with a check for codes and formats, and identifiers of one consistent kind.
- Nullability: required facts are NOT NULL; every nullable column has a stated meaning for null.
- Defaults: only where the documents give one; no default that hides a missing value.
- Constraints: CHECK for value lists, ranges and formats the documents state; UNIQUE for every natural key and every "only one" rule; rules that span rows or tables named with where they are enforced (constraint, trigger, transaction or code) and tested.
- Personal and sensitive data: marked, with the documents' masking, retention and logging rules applied.

Blocking: a column whose type, nullability or constraint contradicts a stated rule, a stated rule that nothing enforces, or a required fact with no column.

## Keys and relations

Every table has a primary key. Every reference is a foreign key, with ON DELETE chosen on purpose (restrict for records that must survive, cascade only for parts that cannot exist alone). Cardinality and optionality in the diagram match the business rules, and the diagram matches the table definitions. Polymorphic references (one column pointing at several tables by a type field) are replaced by a shared parent table or one column per target, unless the documents say why not. Blocking: a reference with no foreign key, a cascade that can delete records that must be kept, or a diagram that disagrees with the tables.

## Detail by stage

- Spec: tables this change creates or alters need column-level definitions (type, nullability, constraints, keys). Tables planned for later changes need entity-level definitions and the change that creates them.
- Plan: each table and constraint maps to a migration step and a test that proves the rule.
- Build: the migrations match the approved spec and plan exactly; any difference is a finding.
