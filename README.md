# dev-harness

A Claude Code plugin marketplace with one plugin, `harness`: the development harness shared by this owner's projects.

## What the harness plugin provides

- Skills: `harness:ethics`, `harness:product-need`, `harness:architecture`, `harness:data-performance`, `harness:delivery-operations`, `harness:compliance`, `harness:capture-intent`.
- Agents: `harness:ethics-reviewer`, `harness:principal-reviewer`.
- A PreToolUse hook that blocks Write and Edit under `secrets/` and `.env*` paths. It guards the file tools only; it does not constrain shell commands.
- Automation scripts in `plugins/harness/automation/` and two reusable GitHub workflows in `.github/workflows/` that advance approved intent, spec and plan documents and review every proposal. See [docs/intent-automation.md](docs/intent-automation.md).

Projects keep their own role agents, project skills, templates, tests and release workflows. A project agent preloads a harness skill as `harness:<skill>`.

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
