---
name: architecture
description: Use when writing or reviewing a spec or plan. Technology choices, web, mobile, databases, design consistency and distributed design.
---
# Architecture review

Apply the sections that match what the change touches. Recorded project constraints (CLAUDE.md, an approved intent or spec) take precedence: raise a conflict with them as an owner question, not a failure.

## Technology choices

Apply to the product intent, whose Technology choices section records the platform (web or mobile), languages, frameworks, data stores and hosting. Apply again only to a later change that is architecture-level: a new database, framework, language, service or platform. Otherwise cite the product intent and skip this section.

Use the domain's and stack's established best practices. Survey the current popular options with their trade-offs before settling on one. Do not anchor on the first or familiar choice. Blocking: a new framework, language, service or major library chosen with no alternatives considered. When you question a choice, name the option you would pick for this product and why, in the finding's `proposed` field. An owner ruling with a reason, in the document or as a PR comment, settles the choice.

## Web services and sites

State the test coverage and the industry testing layers used: unit, integration, contract, end-to-end and accessibility. Justify the framework and the interface style (REST, GraphQL, gRPC, server-rendered or client app). Prefer current, accessible UI widgets over dated ones. Blocking: new endpoints or screens with no stated tests.

## Mobile

Use one cross-platform language or framework. Do not fork per platform. Require tests that keep iOS and Android at feature and experience parity, and tests across small, large and tablet screen sizes. Blocking: separate per-platform implementations without an owner ruling, or no parity tests.

## Databases

Decide SQL or NoSQL from the access patterns, consistency and query needs. Decide hosted or self-hosted. Consider sharding and cell-based architecture where scale or blast radius needs it. Keep a data access layer abstract enough to swap the data source. Use industry-standard libraries only where they give the intended benefit. Blocking: storage chosen without stated access patterns, or data access spread through business code.

## Design consistency

Find conflicts between requirements, design, contracts and existing behaviour. Push back on wrong assumptions. List every assumption that is not verified and how it will be verified. Blocking: a contradiction between parts, or a load-bearing assumption with no verification.

## Distributed design

Look for race conditions, lost updates, duplicate processing, ordering and idempotency gaps, and bottlenecks (single writers, global locks, hot keys, shared queues). Design for horizontal scaling from day one. Do not rely on bigger machines. Blocking: an unhandled race, a single shared bottleneck on a hot path, or a design that scales only vertically.
