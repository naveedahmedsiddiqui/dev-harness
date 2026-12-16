# dev-harness

A Claude Code plugin marketplace with one plugin, `harness`: the development harness shared by this owner's projects.

## What the harness plugin provides

- Skills: `harness:ethics`, `harness:product-need`, `harness:architecture`, `harness:data-performance`, `harness:delivery-operations`, `harness:compliance`, `harness:ui-standards`, `harness:security-standards`, `harness:review-report`, `harness:comment-answers`, `harness:address-comments`, `harness:capture-intent`.
- Agents: `harness:researcher`, `harness:designer`, `harness:planner`, `harness:implementer`, `harness:verifier`, `harness:reviewer`, `harness:ethics-reviewer`, `harness:principal-reviewer`, `harness:data-model-reviewer`.
- A PreToolUse hook that blocks Write and Edit under `secrets/` and `.env*` paths. It guards the file tools only; it does not constrain shell commands.
- Automation scripts in `plugins/harness/automation/` and reusable GitHub workflows in `.github/workflows/` that advance approved intent, spec and plan documents and review every proposal, with a table of who reviewed it and what each found. On request they also answer review comments and open a PR with the fixes. A `Ruling:` comment from the owner overrules a finding and re-runs the review. See [docs/intent-automation.md](docs/intent-automation.md).

Each project must supply two skills of its own in `.claude/skills/`: `brand` and `security`. The agents load them next to the shared ones. Projects also keep their templates, tests and release workflows.

## Install

On a desktop:

    claude plugin marketplace add naveedahmedsiddiqui/dev-harness
    claude plugin install harness@dev-harness

In a project, commit the marketplace and plugin in `.claude/settings.json`:

    claude plugin marketplace add naveedahmedsiddiqui/dev-harness --scope project

and add `"enabledPlugins": {"harness@dev-harness": true}`.

## Develop

    claude plugin validate .
    python3 -m unittest discover -s tests
    claude --plugin-dir ./plugins/harness

plugin.json has no version, so each commit is a new version for installed copies.
