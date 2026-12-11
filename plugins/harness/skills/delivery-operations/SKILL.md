---
name: delivery-operations
description: Use when writing or reviewing a spec, plan or code. CI/CD pipeline stages, monitoring, metrics and logging.
---
# Delivery and operations review

## CI/CD

Expect a full pipeline: build, unit tests, regression and integration tests, and load or performance tests, as one stage or separate stages, before promotion. New behaviour needs a test in the stage that would catch its regression. Blocking: new behaviour with no automated test in the pipeline. A missing load-test stage is blocking only when the change affects throughput or latency. Otherwise note it.

## Monitoring

Use the platform's telemetry for logs, metrics and alerts. A different approach is allowed, but the review must ask whether it is needed and what the plan is. Emit metrics from code for the behaviour that matters: request rate, errors, latency, and business outcomes. Define alerts with a threshold and an owner.

- **Metric naming:** lower-case, dot- or underscore-separated, namespaced by service, with the unit in the name (for example `claims_api.lookup.latency_ms`). Use bounded labels only, never IDs or user input.
- **When to log:** errors with context, state changes and security-relevant events, at the right level. Do not log customer payloads or secrets. Do not log in hot loops. Prefer a metric when you only need a count.

Blocking: a new service or endpoint with no metrics or alert plan, or a log line that records customer data.
