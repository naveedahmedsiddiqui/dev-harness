---
name: data-model
description: Use when writing or reviewing a spec, plan or code change that stores data. Entity coverage, schema fit, columns, types, constraints, keys and relations, checked against the product and the change.
---
# Data model review

Check the data model (ERD, table definitions, migrations) against what the product and the change need. Read the product intent, the change's intent, any plan the documents cite, and the spec, plan or diff. Skip, and say so, when the change stores no data. Each check has an ID. Writers return a check table naming, for each check that applies, where the document or code meets it, or why it does not apply. Reviewers cite the ID in every finding; a blocking finding with no ID of a check the reviewer was given becomes advisory, as a proposed new check. Reviewers also get reference.md, the reasoning behind each check; apply it when a check needs judgment.

- **DM-1 Entity coverage.** Blocks: an entity the change needs with no table and no reason (such as "created by HP-0xx"), or a table no document asks for. Verify: put the entity table (entity, source, table, covered) in the report notes.
- **DM-2 Schema fits the product.** Blocks: a design that cannot hold a stated business rule or workflow, or rules out a stated need such as audit, reporting or retention. Verify: walk each workflow state and rule through the tables.
- **DM-3 One fact, one place.** Blocks: the same fact stored twice with no rule keeping the copies in step; a 3NF exception with no stated reason. Verify: look for repeated columns and derived values.
- **DM-4 Column types.** Blocks: a type that contradicts the stated values: money as whole-unit integers, timestamptz for moments, date for days, checked text for codes. Verify: each column against the documents.
- **DM-5 Nullability and defaults.** Blocks: a required fact that is nullable, a nullable column with no stated meaning for null, or a default that hides a missing value. Verify: each column.
- **DM-6 Constraints enforce stated rules.** Blocks: a stated value list, range, format, natural key or "only one" rule that nothing enforces, or a cross-row rule with no named enforcement and test. Verify: CHECK, UNIQUE, partial index, trigger or transaction, each named.
- **DM-7 Personal data marked.** Blocks: personal or sensitive columns without the documents' masking, retention and logging rules. Verify: each personal column.
- **DM-8 Keys and relations.** Blocks: a table with no primary key, a reference with no foreign key, a cascade that can delete records that must be kept, or a polymorphic reference without a reason. Verify: every reference names its foreign key and ON DELETE.
- **DM-9 Diagram matches tables.** Blocks: cardinality, optionality or columns in the diagram that disagree with the table definitions or the rules. Verify: compare the ERD with each table.
- **DM-10 Detail for the stage.** Blocks: a spec without column-level definitions, indexes, its schema as SQL, and a migration step and test per table and constraint for the tables it creates or alters (the code is built straight from it); a build whose migrations differ from the approved spec. Verify: by stage.
