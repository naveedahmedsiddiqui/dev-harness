---
name: review-report
description: Use when reporting the result of a review of an intent, spec, plan or code change. The shape every reviewer's report must have.
---
# Review report

Every reviewer reports in the same shape, so the owner can see at a glance who reviewed the change, what each found, and why a reviewer had nothing to raise.

| Field | Content |
|---|---|
| reviewed | What you read and which checks you applied, in one to three sentences. Include what you skipped because the change doesn't touch it. |
| verdict | `block`, `concerns` or `pass`, by the rules below. |
| findings | One entry per problem: severity, title, location, detail, fix. |
| no_findings_reason | Required when there are no findings. Otherwise empty. |
| notes | Anything useful that isn't a problem, such as what the evidence proves and which manual checks remain. May be empty. |

## Verdict

- **block:** at least one blocking finding. Anything that needs an owner ruling is blocking. The check fails.
- **concerns:** only advisory findings. The check does not fail.
- **pass:** no findings.

## Findings

- Mark a finding `blocking` only where your instructions or skills make it blocking. Everything else is `advisory`.
- Raise a finding only if you want something changed or answered. Observations, confirmations and praise belong in notes.
- Write the title as the problem in one short plain sentence. It is shown alone in the summary table.
- Report a problem once. If an earlier reviewer's report already covers it, don't repeat it.

## Nothing to raise

Having no findings is a normal result. Don't invent one. Give the reason in no_findings_reason: say what you checked and why it holds for this change. "No issues found" is not a reason.

When no structured output is requested, write the same fields as headings.
