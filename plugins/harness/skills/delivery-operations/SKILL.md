---
name: delivery-operations
description: Use when writing or reviewing a spec, plan or code. CI/CD pipeline stages, monitoring, metrics and logging.
---
# Delivery and operations review

Use the platform's telemetry for logs, metrics and alerts unless the documents say why not. Each check has an ID. Writers return a check table naming, for each check that applies, where the document or code meets it, or why it does not apply. Reviewers cite the ID in every finding; a blocking finding with no ID of a check the reviewer was given becomes advisory, as a proposed new check. Reviewers also get reference.md, the reasoning behind each check; apply it when a check needs judgment.

- **DO-1 Tests in the pipeline.** Blocks: new behaviour with no automated test in the stage that would catch its regression. A missing load-test stage blocks only when the change affects throughput or latency. Verify: each behaviour maps to a pipeline test.
- **DO-2 Metrics and alerts.** Blocks: a new service or endpoint with no metrics (rate, errors, latency, business outcomes) or no alert with a threshold and an owner. Verify: the monitoring plan names each.
- **DO-3 Metric naming.** Blocks: never on its own; advisory: names not lower-case and namespaced with the unit, or labels that are IDs or user input. Verify: each metric name and label.
- **DO-4 Logging.** Blocks: a log line that records customer data or secrets. Verify: each log line; errors with context, state changes and security events are logged, hot loops are not.
