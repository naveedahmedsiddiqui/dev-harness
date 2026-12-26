# Intent automation

The harness turns approved stage documents into proposals for human review, and reviews every proposal before it can merge. A project calls three reusable workflows from this repository, and it keeps its own brand and security skills, templates, tests and release path.

## What counts as approval

Use a protected main branch. A human approves a PR, then GitHub merges the first version of exactly one stage document for that change. The PR approval and merge is the approval: documents carry no status or approval record, and status text inside a Markdown file has no authority. The decisions ledger holds real owner questions only; it refuses an open question that just asks the owner to approve or sign off the document or PR under review, and the harness drops such questions from the reviewers' reports. Each new document for a given change belongs in a separate PR. The router supports distinct changes in one push. The initial repository import is ignored.

## Intents are an append-only history

One intent goes through three stages, each reviewed, each merged by the owner:

1. **Intent PR.** A person adds `intent/<change>/intent.md` (`/harness:capture-intent`). The ethics and principal reviewers check it against the product intent, the earlier intents, the product spec and the reference plan. Each departure the intent does not name under "Replaces", and no ruling settles, is a question for the owner (PR-5) and blocks until it is named or ruled.
2. **Spec PR.** When the intent merges, the researcher and the designer update `spec/spec.md` in place to carry it, and append a dated amendment to the reference plan, in one PR. The spec is fully detailed, because the code is built straight from it: every table, column, constraint and index, the schema as SQL, each endpoint, screen, error, setting, metric and alert, and the acceptance cases. Lint checks it and applies its SQL to a throwaway Postgres, and the spec roster reviews it; a missing detail, such as an index for a new foreign key, blocks here.
3. **Code PR.** When the spec merges with the change under "Intents applied", the implementer changes the code, the database migration and the tests. The PR description carries a **change summary** the implementer writes for the reviewers (what changed and which requirements each part meets); it is not a file in the project. The project's checks and the build roster review it. Its merge completes the intent.

   **An implementation may take several code PRs.** When the build is too large for one reviewable PR, it is split into as many code PRs as it needs, each built from the same spec and reviewed the same way. Every code PR's title says which part it is and how many there are in total, for example `HP-003 build, part 2 of 4: data layer and lists`, so the owner can see at a glance how many PRs each stage holds and how many are left. The first PR's description lists every part and what each covers; when the count changes, the next PR's title uses the new total and its description says why. The reviewers read the part from the title: in an earlier part, work left for later parts is listed as remaining and does not block, while the last part must complete the change. A build in a single PR is titled `part 1 of 1`. The intent is complete when its last part merges.

**A project may have its sessions write the spec, the code, or both.** `design-stage: false` and `build-stage: false` in its `intent-flow.yml` call turn the CI writers off. The session then writes the same PR, edits `spec/spec.md` in place, adds the change to its "Intents applied" list and keeps its questions in the ledger. The PR's lint, reviews and owner decisions are the same, because reviews are picked by what a PR changes. Editing in place suits a spec too long for one reply: the CI designer returns the whole document at once, and a long one can come back with parts missing. The CI self-check does not run on a session's draft, so the project should run the stage's reviewers before a push. Nothing starts by itself while no session is running.

There is no plan stage. A `plan.md` merged before plans were dropped still starts its change's build.

- **The product intent is the first intent.** It defines the product. Every later change to the product, a new feature or a change in behaviour, is a new intent.
- **A merged intent never changes.** Not the product intent, not a later intent: no correction, no answer to an open question, no update to match a ruling. A change that reverses or conflicts with an earlier intent is a new intent that names the earlier intent and what it replaces. The latest intent wins.
- **Intents may contradict each other; the spec may not.** The intents record what was asked and when. The product has one spec, `spec/spec.md`: what the product does now, the combined result of every merged intent and ruling, with no contradictions. The app follows the spec.
- **Each intent updates the one spec.** When an intent merges, the design step rewrites `spec/spec.md` to carry it: what the intent adds or replaces, with everything else kept. The harness keeps the spec's generated "Intents applied" section, the changes it carries in the order they were applied; the designer never writes it. A change has no spec of its own. Its open questions and rulings stay in its ledger, `intent/<change>/decisions.json`, and its plan, `intent/<change>/plan.md`, covers only what it adds or changes.
- **The reference plan gets amendments, not rewrites.** A project may keep the owner's original plan as a reference (`reference-plan` input). CI never builds from it. Intents are reviewed against it, and each spec PR also appends a dated amendment to it, under "## Amendments", saying what that intent adds or changes. Its original text never changes, and a PR that rewrites it fails assess. The spec, by contrast, is rewritten in place, with no amendment sections, so it always reads as the current product.
- **CI enforces it.** A PR that changes or deletes an intent or product intent already on main, or drops a change from the spec's "Intents applied", fails assess with the reason. So does a PR that adds or changes a per-change `intent/<change>/spec.md`. Before an intent merges, its own PR may change it freely.
- **Questions an intent leaves open** go to the decisions ledger, or into the later intent that settles them, never back into the merged intent.
- **Each change keeps its own ledger, and later changes read the earlier ones.** The writers and reviewers of a change see the rulings in every earlier change's `decisions.json`, with their questions, options and links. A question an earlier ruling settles is not asked again: the spec applies the ruling and cites it with its change, such as "HP-001 D34", and the ledger refuses a repeat of a ruled question. Lint checks that each such reference resolves in that change's ledger, and once the spec carries more than one change, that every decision reference names its change.
- **Corrections to the spec or a plan** are reviewed as that stage: a spec PR that adds no change to "Intents applied" is reviewed under the latest change it lists, and a PR that changes one existing plan gets the plan review. A correction never changes behaviour an intent did not ask for; that needs a new intent. Changing an accepted spec or plan does not regenerate later stages.

| Event on GitHub | Role started by CI | Result |
|---|---|---|
| Author starts a change in Desktop | Main Claude session, explicitly invoke /harness:capture-intent | Human opens the intent PR |
| First intent.md merges | researcher followed by designer, with research passed into design | Spec PR: `spec/spec.md` updated to carry the intent |
| The spec merges with a new change under "Intents applied" | implementer, for that change | Code and tests PR, with a change summary in its description |
| A PR that adds one intent.md or plan.md, changes the spec for one change, or corrects the spec or one plan, opens or changes | harness:ethics-reviewer, then harness:principal-reviewer, then for a spec or plan harness:data-model-reviewer, in the assess job | Pass or fail in the required assess check, with a summary table and the reports in the run summary and PR comments |
| Implementation PR opens, reopens or changes | The project's test command, then verifier, reviewer, harness:ethics-reviewer, harness:principal-reviewer and harness:data-model-reviewer in fresh sessions | Pass or fail in the required assess check, with a summary table and the reports in the run summary and PR comments |

All nine roles are plugin agents. They use shared skills as `harness:<skill>`, and two skills that **each project must supply** in `.claude/skills/`: `brand` (product name, vocabulary, wording rules) and `security` (the project's own security limits, on top of harness:security-standards). Short files are fine. CI stops if one is missing. The desktop skips a missing skill without a warning.

| Role | Skills |
|---|---|
| researcher | harness:security-standards, security, harness:ui-standards |
| designer | brand, harness:ui-standards, harness:security-standards, security, harness:compliance, harness:ethics, harness:product-need, harness:architecture, harness:data-model, harness:data-performance, harness:delivery-operations |
| planner | harness:security-standards, security, harness:compliance, harness:ethics, harness:architecture, harness:data-model, harness:data-performance, harness:delivery-operations |
| implementer | brand, harness:ui-standards, harness:security-standards, security, harness:ethics, harness:data-model, harness:data-performance, harness:delivery-operations |
| verifier | harness:ui-standards, harness:compliance, harness:review-report |
| reviewer | harness:security-standards, security, harness:compliance, harness:review-report |
| ethics-reviewer | harness:ethics, harness:review-report |
| principal-reviewer | harness:product-need, harness:architecture, harness:data-performance, harness:delivery-operations, applying the sections for the stage, and harness:review-report |
| data-model-reviewer | harness:data-model (entity coverage, schema fit, columns, types, constraints, keys and relations, at the detail for the stage), harness:data-performance for the indexes the model needs, and harness:review-report |

Don't give a project skill the same name as a harness skill. The agents also read the project's `CLAUDE.md` for its layout and commands, and the reviewer reads its `REVIEW.md`.

The CLI selects each role with --agent, so it runs as the active agent for that headless session. CI loads this plugin with --plugin-dir from the same harness checkout as the scripts, so the agents, skills and hook match the scripts that run them. Claude Code does not preload an agent's `skills:` list when the agent is started with --agent, so stage.py puts the full text of each listed skill into the role's system prompt, and stops if one is missing. Write the list on one line: `harness:<skill>` is a plugin skill, and a bare name is a project skill in `.claude/skills/`. The verifier and reviewer see the exact PR diff and test evidence. Neither executes candidate code. An ordinary CI runner executes the candidate tests first. Browser evidence remains a manual check unless you add an automated browser job.

## Self-check before a PR opens

Before a spec, plan or build proposal is published, the reviewers on its stage's roster read the draft (all but the verifier, which needs CI evidence), in bounded rounds:

- **Round 1 is a full review,** as in CI: each reviewer reads the earlier reports, the decisions ledger and the writer's check table.
- **The writer fixes blockers only,** as exact replacements in the document (the implementer edits the code in place). Advisories are not sent back: they go to the PR body. New owner questions go to the ledger as open decisions.
- **Rounds 2 and later only verify.** Each reviewer with open blockers gets them and the diff of the changes, answers fixed or not for each, and may raise a new finding only for the changed lines. These rounds run on the roster entry's `verify` options (Sonnet at medium effort by default); when that leaves no valid answer, the reviewer's own model tries once more.
- **It stops** when no blocker is open, when a revision changes nothing, or when a verify round finds nothing fixed.
- **The findings are saved** with the proposal as `intent/<change>/review/<spec|plan|build>-findings.json`: each finding with its check ID, status (open, fixed or advisory) and rounds. The PR body lists what is still open, the advisories and the owner questions.
- **The PR review starts from them.** The review's evidence step saves the PR's findings file; each reviewer gets its findings, by ID and status, as data to verify first, and marks a finding that continues one with its ID in `self_check`. The summary counts the blockers first raised at PR time, by check ID: the checks the writers keep missing.

Set the `self-check-rounds` input to 0 to turn it off, or up to 3; the default is 2, a full review and one verify round. The comment-answering workflow checks its fixes with a full review each round: after it applies them, the stage's reviewers read the fixed document or code, and if one blocks, the document's owner (by exact replacements) or the implementer revises before the fixes are pushed; a revision is held to the same files as the fixes. `address-comments.yml` has its own `self-check-rounds` input, default 1. The job summary shows each round, and the job log shows the reports.

## Calling the workflows

The project keeps short workflows that call these with `uses: <owner>/dev-harness/.github/workflows/<file>@main`:

- `intent-flow.yml`, on push to main and on workflow_dispatch with a `change` input. Inputs: `change-prefix` (for example CT), `retry-change` (pass `${{ inputs.change }}`), `build-paths` (space-separated folders, each ending in /), `build-excluded-suffixes`, `build-instructions` (the same scope in words, for the implementer), `commit-name`, `claude-code-version`, `app-id`, and optionally `check-command` (see "Deterministic checks first"), `self-check-rounds` (default 1; see "Self-check before a PR opens") `design-stage` (default true; false turns the designer off without removing it, so a merged intent starts no spec PR and a design retry is refused) and `build-stage` (default true; false turns the implementer's build stage off without removing it, so a merged spec starts no build PR and a build retry is refused). Use `secrets: inherit`. The publish job reads SDLC_APP_PRIVATE_KEY from the `sdlc-publisher` environment (input `publisher-environment`).
- `intent-review.yml`, on pull_request to main. Inputs: `change-prefix`, `check-command` (the project's tests and checks), `comment-marker` (hidden comment marker, kept per project), `claude-code-version`, and optionally `ignored-authors` (accounts whose rulings never count, such as the bot that opens PRs) and `build-paths` (the folders whose changes are code, as for intent-flow.yml; see below). Pass the secret CLAUDE_CODE_OAUTH_TOKEN. The calling job must grant `pull-requests: write` for the comment job.
- `address-comments.yml`, on workflow_dispatch with a `pr` input. Inputs: `pr` (pass `${{ inputs.pr }}`), `change-prefix`, `build-paths`, `build-excluded-suffixes`, `build-instructions`, `comment-marker`, `commit-name`, `claude-code-version` and `app-id` as above, `ignored-authors` (accounts never answered), `max-threads` (default 10). Use `secrets: inherit`. The calling job must grant `pull-requests: read`. Set a concurrency group in the calling workflow, so two runs never answer the same thread. GitHub offers the workflow only once its file is on main.
- `ruling-rerun.yml`, on `issue_comment` (types created and edited). Inputs: `review-workflow` (the file name of the project's review workflow, for example `intent-review.yml`), `ignored-authors` as for the review, and optionally `app-id` and `publisher-environment`, the same as for intent-flow.yml, so that a ruling on a ledger decision is committed to the ledger. With `app-id` use `secrets: inherit`; without it, the workflow needs no secrets. The calling job must grant `contents: read`, `actions: write` and `pull-requests: read`; GitHub refuses to start it with less. See "Owner rulings" below.
- `owner-hold.yml`, optional, on `pull_request_target` to main (types opened, reopened, synchronize, ready_for_review, labeled and unlabeled). Inputs: `owner-label`, `protected-paths`, `review-workflow` and `app-id`; set `owner-label` and `protected-paths` to the same values in `intent-review.yml`. Use `secrets: inherit`. The calling job must grant `contents: read`, `actions: write` and `pull-requests: read`. See "Merging without an approval" below.
- `coverage-gate.yml`, as a job in the project's release workflow; make the production job need it. Inputs (all optional): `settings` (default `.claude/harness/coverage.json`), `python-version`, `node-version`, `coverage-version`, `c8-version`, `postgres-version` (default 17). It needs no secrets. See "Coverage gate" below.

GitHub names checks from a called workflow `<calling job> / <job>`. If the calling job is `review`, require `review / assess` in the branch ruleset.

## Install once in a project

1. Add the marketplace and enable the plugin in the project's `.claude/settings.json` (`extraKnownMarketplaces` and `enabledPlugins`, as written by `claude plugin marketplace add <owner>/dev-harness --scope project`).
2. Set the Actions repository variable CLAUDE_CODE_VERSION to an exact, tested npm version of @anthropic-ai/claude-code. Set the Actions secret CLAUDE_CODE_OAUTH_TOKEN to the one-year token that `claude setup-token` prints. All three workflows sign in to a Claude plan with it. Replace it before it expires. Each model invocation defaults to a USD 3 estimated cap; adjust HARNESS_BUDGET_USD and job timeouts to your workload.
3. Create a GitHub App for PR publication. Disable webhooks if unused. Grant repository Contents: read/write, Pull requests: read/write, and the default Metadata permission. Install it on the project repository only. Set the repository variable SDLC_APP_ID. Create the GitHub environment sdlc-publisher, restrict it to main, and place SDLC_APP_PRIVATE_KEY in its environment secrets.
4. Protect main with PR approval, current checks and stale-review dismissal. Require the project's own validation check and `<calling job> / assess` after these names have appeared. Require human review of workflow and automation changes, in the project and in this repository. Do not run untrusted fork code with the model credential.

## Execution and recovery details

The router computes added intent and plan paths between the push before/after SHAs, and the changes the spec newly lists under "Intents applied". It accepts IDs like `<prefix>-002-display-label`. Multiple new stages for one change in one push fail routing. A change in the spec requires its intent, and an added plan requires the intent and the spec carrying the change (or, for a change designed before the one spec, its own `spec.md`). Generated files enter through review. The generator has a read-only GitHub token with checkout credentials disabled. Only the implementer gets file-edit tools. A separate publisher applies the exported patch to a clean index and checks the staged file paths and modes against `build-paths` before using its installation token. Keep `build-instructions` in step with `build-paths`.

Each source merge produces a deterministic branch and PR. Rerun a failed Actions run after repairing credentials, increasing a budget or resolving a transient error. If the source workflow or an accepted document needs repair, a rerun uses the old revision. Instead, merge the repair, then start the project's advance workflow with **Run workflow** on main and enter the change ID. The retry runs the stage after the change's latest accepted document, using current main. It is refused from any other branch. A design or plan retry stops if its destination document already exists. Retries publish on a new branch named for the current main SHA. An existing proposal is reused rather than force-pushed. Closing a proposal stops that path. Reopen it to continue. For matrix batches, a failed generation holds publication of the batch until a successful retry.

PR verification uses the GitHub merge result for tests, the project's base-branch skills and documents, and this harness's agents, scripts and plugin for assessment. A mid-run PR head change aborts that assessment; the new synchronize event starts another. Tests and role verdicts must pass. Reviewers see manual verification gaps in the report. A successful check does not constitute human sign-off.

Stage-document PRs get the same treatment. **Reviews are picked by what a PR changes, not by its branch name or its stated purpose**, and a PR that changes more than one stage gets every review that applies (classify.py):

- **Each stage document it proposes or corrects gets that stage's gate review.** That means an added intent, plan or product intent, each change the spec newly lists under "Intents applied", a spec correction (reviewed under the spec's latest change), and a corrected plan. The gate reviews the PR's copy of that document against the upstream records already on main. For the spec, it reviews what the PR changes and checks the whole spec still has no contradictions.
- **Code gets the build review.** Code means a generated build branch, or a change to a file under the project's `build-paths`, whatever the branch. The build review is for the change the branch names. Otherwise it is for the change the PR title names, in full or by number (`HP-003`). Otherwise it is for the spec's latest change. A PR that changes code with no change to review it against fails assess: name the change in its title.
- **Mixed PRs still get every review.** An intent with the spec, or the spec with code, should not happen in the normal flow. If one is raised anyway, it still gets each review. They run one after the other in the same jobs, so the required checks keep their names. Each review posts its own summary and report comments, and carries only its own findings into the next round.

A PR that changes or deletes an intent already on main (see "Intents are an append-only history") fails assess, and so does one that cannot be classified. A PR from a fork is never reviewed by a model. If a persona fails a document, fix the document in the same PR, or rule on the finding: record the ruling in the document, or post it as a PR comment (see "Owner rulings"). A push or a ruling comment reruns the check. The personas accept a recorded ruling only for the item it names.

## The product intent

A project's first intent covers the whole product. Save it as `intent/<PREFIX>-000-<name>/product.md`, from `plugins/harness/templates/product.md`. There is one per project, and every other review needs it on main first: without it, no reviewer runs and the check fails with "No product intent".

It must have `Owner`, `Status`, `Category` and `Sector` lines and the sections Use cases, Users, Need, Existing solutions and Technology choices. `Category` is one of the names in `plugins/harness/config/categories.json`; a project may add or replace categories in `.claude/harness/categories.json` with the same shape. `Sector` is the exact sector, in words.

Its PR gets the `product` review, from the same ethics and principal reviewers. It doesn't start spec or plan generation.

| Question | Product intent | Later intents, specs, plans, code |
|---|---|---|
| Ethics: prohibited items | Every check listed for the category | Only the checks listed for the category, on what the change newly makes possible |
| Ethics: software ethics | Always | Always |
| Ethics: checks not listed for the category | Skipped; a document that needs one has the wrong category, which blocks | Skipped; a change that needs one moves the product outside its category, which blocks until the product intent is updated |
| Need for new software, existing solutions | Yes | No: the reviewer cites the product intent |
| Technology choices | Yes | Only on a spec for an architecture-level change: a new database, framework, language, service or platform |

The Category line, like Owner and Status, can't be changed by an answered review comment, only by a person.

## Who reviewed what

Every reviewer returns the same report: what it reviewed, a verdict, its findings, and a reason when it has none. The shape is in `plugins/harness/config/review-report.schema.json`, and the `harness:review-report` skill explains it.

| Verdict | Meaning | Effect on the check |
|---|---|---|
| pass | No findings | Passes |
| concerns | Advisory findings only | Passes |
| block | A blocking finding. A question only the owner can settle is listed under "Decisions for the owner" instead, and the Owner decisions check tracks it | Fails |
| missing | The reviewer is on the roster but left no valid report | Fails |

A verdict milder than its own findings is raised to match them. If one reviewer does not complete, the others still run.

`plugins/harness/config/roster.json` lists the reviewers for each stage (product, intent, spec, plan, build). To change them for one project, add `.claude/harness/roster.json` there, with only the stages that differ. A listed stage replaces the default list, and it needs at least one reviewer. CI reads the file from the base branch, so a PR cannot drop its own reviewers. The change counts once it is merged.

    {"intent": ["ethics-reviewer"]}

An entry can also be an object that sets the reviewer's model, effort and budget, which Claude Code takes as `--model`, `--effort` (low, medium, high, xhigh or max) and `--max-budget-usd`. Unset values keep Claude Code's defaults and `HARNESS_BUDGET_USD`. Use a smaller model or lower effort for narrow, mechanical checks, and keep the default for judgement-heavy ones.

    {"build": [{"role": "verifier", "model": "sonnet", "effort": "medium"}, "reviewer", "ethics-reviewer", "principal-reviewer"]}

`stage.py` saves each report as `REPORTS/<stage>/<persona>.json`, with the reviewer's run figures (time, turns, tokens and Claude Code's cost estimate) in `<persona>.usage.json`; the summary shows them in its Run column, and on a plan token the cost is an estimate, not a charge. With no product intent, `_harness.json` says why no reviewer ran. CI keeps them all in the run's `agent-reports-<attempt>` artifact. `summarize_reviews.py` then compares them with the roster. To see the same table in a terminal, download that artifact and run this from the project folder:

    python3 <harness>/plugins/harness/automation/summarize_reviews.py intent <reports folder>

When a finding questions a choice, such as a platform, language, framework, data store or host, the reviewer also says what it proposes and why. The report shows it as **Proposed**.

## Decisions ledger

Each change keeps its owner questions in `intent/<change>/decisions.json`:

    {"decisions": [{"id": "D1", "question": "Keep the reset bar after an identity is removed?",
                    "options": ["Keep it", "Clear the link only"], "status": "open",
                    "ruling": "", "ruled_by": "", "link": "", "changes": []}]}

- **Writers add to it.** The designer and planner return new owner questions in a `decisions` field, never in the document. `stage.py` gives each the next id, saves the ledger in `intent/<change>/`, and writes the plan's "Unresolved decisions and owners" section from the ledger, between generated markers (the product spec has none). `decisions.py sync <change> <file>` rewrites that section by hand. A comment fix may not edit it.
- **The owner rules with a PR comment** that starts with the id: `Ruling: D1 Clear the link only; the person can be invited again.` With `app-id` set, `ruling-rerun.yml` commits the ruling to the PR branch's ledger and the document's generated section (`rulings.py record`). That commit starts a new review. A ruling without an id works as described under "Owner rulings".
- **To defer a decision to a due point,** write `Ruling: D18 Defer until plan: <why>`. The ledger marks it deferred with that due point. "Owner decisions" passes until a PR reaches the point, then fails until you rule. A stage (spec, plan, build) is reached by that stage's PR or a later one. Any other name, such as `staging-release` or `urdu-live`, is a milestone that only a workflow running `decisions.py check CHANGE LEDGER --at <milestone>` reaches. Every check's summary lists the deferred decisions not yet due.
- **To settle a decision elsewhere for good,** rule it, for example `Ruling: D4 Decide in HP-010.` It is then ruled.
- **Reviewers read the ledger** as data. A question only the owner can settle goes in their report's `decisions_needed`, not in a blocking finding. They block only when a draft decides an open question, or goes against a ruling.
- **The "Owner decisions" check** (job `decisions` in intent-review.yml) fails while a decision the change depends on is open: every open decision in the PR's ledger, and each open decision in the product ledger (`intent/<PREFIX>-000-<name>/decisions.json`) whose `changes` lists the change. Make it a required check. It runs no model. Locally: `python3 <harness>/plugins/harness/automation/decisions.py check <change>`.

## Merging without an approval

By default a person approves and merges every PR. A project may instead let a PR merge by itself once its required checks pass, unless it carries a label for the owner. It is off until the project sets `owner-label` (for example `needs owner`) in `intent-review.yml` and calls `owner-hold.yml`; other projects see only a skipped "Owner hold" check.

- **The "Owner hold" check** (job `hold` in `intent-review.yml`) runs after the reviews, whatever their result. It adds the label when any reviewer lists something in `decisions_needed`, or "Owner decisions" did not pass, and it fails while the label is on. Require it: until it reports, GitHub does not merge.
- **It fails when it cannot tell:** no reports, a newer commit, or a GitHub error. It is never skipped, because GitHub counts a skipped check as passed.
- **Only the owner takes the label off:** a person with write access who is not in `ignored-authors`. That answers the questions raised up to then. If any other account takes it off, the check puts it back. A later review's questions add it again.
- **`owner-hold.yml`** turns on GitHub's auto-merge with the GitHub App, so that the merge starts the project's push workflows, and runs "Owner hold" again when the label changes. A PR that changes one of `protected-paths` (such as the workflows, which no reviewer reads) gets the label and no auto-merge, so the owner merges it.
- **Repository settings:** first require `<calling job> / assess`, `<calling job> / Owner decisions` and `<calling job> / Owner hold` in the ruleset, then remove its approval rules, then allow auto-merge.
- Anyone with write access can still merge a PR whose required checks pass. The label is a check on mistakes, not on a hostile account.

## Check IDs

Each review skill is a numbered list of checks: ET (ethics), AR (architecture), DM (data model), DP (data performance), DO (delivery and operations), PN (product need), PR (principal: scope traced to the intent, open decisions left open, acceptance cases), SEC (security standards), UI (UI standards) and CO (compliance). Each check says when it blocks and how to verify it. The reasoning behind them is in each skill's `reference.md`, which only reviewers get. A project's own skills may add checks in the same form, `- **XX-1 Name.** Blocks: ... Verify: ...`.

- **Writers** return a check table with the spec or plan: for each check, where the document meets it or why it does not apply. The job summary shows it, and the self-check reviewers read it as claims to verify.
- **Reviewers** put the check ID in each finding's `check`. A blocking finding that names no check the reviewer was given (or a ledger decision ID) counts as advisory. The summary lists these under "Proposed new checks"; to make one block in future, add it to a skill.

## Deterministic checks first

Checks that need no model run before any reviewer, so reviewers are not paid to find what a script can.

- **Spec and plan lint** (`spec_lint.py`): required sections, every requirement (R<n>) has an acceptance case (A<n>.x), no requirement or case defined twice, every R, A and decision ID referred to exists, the plan's generated decisions section matches the ledger, the spec lists the intents it carries (LINT-12), and in the spec's schema section each table has a primary key, no column twice, and each foreign key says ON DELETE. A project adds its own rules in `.claude/harness/lint.json` (keys in `config/lint.json`): required sections, `entities` the spec must name (the build plan's tables), `settings.contract` (a file such as CLAUDE.md; a setting the document introduces must be in it or named by a ledger decision), and `plan.require_sql`.
- **Plan SQL** (`sql_check.py`): with `plan.require_sql`, the plan carries its migration in ```sql blocks. The Lint job lints it (duplicate columns, foreign keys without an index that starts with them) and applies it in one transaction to a throwaway Postgres (`postgres-version` input, default 16).
- **Writers fix first.** After the designer or planner writes, the lint runs; problems go back to the writer with their lines, up to two times, before the self-check reviewers read the draft. With intent-flow's `check-command` input set, a build runs the project's checks after the implementer, and failures go back to it up to two times. The checks run with tokens and keys removed from their environment.
- **In the PR review,** the Lint job (spec and plan PRs) and the project checks (build PRs) run first. If they fail, no reviewer runs, and the summary says why.
- **Locally,** the plugin's Stop hook runs the same lint on the specs and plans the session changed, and `stop.command` from lint.json (for example `bash scripts/check.sh`) when code changed. It blocks the stop with the problems, once: if nothing changed when Claude tries to stop again, it lets it stop and lists what is left. It runs only in projects with `.claude/harness/lint.json`, and never in GitHub Actions.

## Models and effort

`config/writers.json` sets the model and effort of each writer: designer, planner and implementer run on Opus at high effort. Each roster entry sets its reviewer's: Opus at medium effort. A project may override either in `.claude/harness/writers.json` (roles researcher, designer, planner, implementer) or `.claude/harness/roster.json`, with `model`, `effort` (low to max) and `budget_usd`. An unset option keeps Claude Code's default.

## Owner rulings

To overrule a finding, post a PR conversation comment that starts with `Ruling:` and gives the reason, for example:

    Ruling: Cloud Run stays. The release gates and the private ID-token access are built on it, and the demo needs nothing else.

A ruling counts only when its author is a person with write access who is not the PR's author and not in `ignored-authors`. `ruling-rerun.yml` re-runs the PR's latest review on the same commit, waiting for it first if it is still running, so the required check and any approval stay on that commit. The review's evidence step reads every ruling on the PR and passes them to each reviewer as data.

A ruling that clearly addresses a finding and gives a reason clears it: the finding stays in the report as advisory, with a link to the ruling. The summary lists every ruling the reviewers read, under "Owner rulings the reviewers read", with the findings each one clears. The list comes from the rulings themselves, so it is there even when a reviewer leaves the cleared finding out of its report. A ruling with no reason, or one that matches no finding, clears nothing, and the reviewer says why. A ruling covers only what it names. It stays on the PR; it is not copied into the document. Editing a ruling comment re-runs the review too.

On the PR there is one summary comment with a row per reviewer, and one comment per reviewer with the full report. Later runs edit these comments instead of adding new ones. A separate comment job posts them with the only PR-write token in the workflow. It runs no model and no PR code. The model job keeps a read-only token. @-mentions in report text are neutralised so they notify nobody.

## Answering review comments

Comment on lines of a PR under **Files changed**, as you would for a colleague. Nothing runs when you comment. When you are ready, start the project's `address-comments.yml` workflow on main, with a PR number or empty for every open PR. From Claude Code, `/harness:address-comments` starts it for you. There is no schedule. A project without that workflow has its session answer them, with the same rules; the skill says how. The steps below are the workflow's.

1. **Scan, no model.** `find_open_threads.py` lists the unresolved threads whose latest comment is from a person with write access and has no answer yet. If there are none, the run ends. Conversation comments are not read, because they cannot be resolved. Fork PRs, PRs that don't target main, and accounts in `ignored-authors` are skipped.
2. **Decide.** The role that owns the file answers: designer for spec.md, planner for plan.md, principal-reviewer for intent.md and everything else. A thread it flags for ethics is decided by the ethics-reviewer. The rules are in the `harness:comment-answers` skill.
3. **Fix.** A PR that adds a stage document can only have that document changed, by exact text replacement, and never its Owner or Status line. Any other PR can only have files under `build-paths` changed, by the implementer. For other files the role can only reply.
4. **Publish.** A separate job with the GitHub App's token checks the changed files again, pushes one commit with the fixes to the PR's own branch, and replies in each thread. It runs no model and no PR code.

| Reply | Meaning |
|---|---|
| Fix | The change is in the linked commit on the PR |
| Fix needed, not made | The role agrees, but the harness could not make the change; the reply says why |
| Explain | An answer, with no change |
| Push back | The role disagrees; you decide |

The PR also gets one comment with a table of the latest run. The harness never resolves a thread and never merges. To continue a thread, reply in it and run again: only threads with a new comment are answered.

The fix commit is a push to the PR, so the PR's normal checks and review run again on it, and it dismisses an earlier approval if main is set up to do that. Read the commit before you approve. If you don't want a fix, say so in the thread and run again, or revert the commit. The App is the last to push, so your approval counts when main requires approval of the most recent push. A separate fix PR would not work there: merging it makes you the last to push, and with no other approver the PR stays blocked.

The push is never forced. If someone pushes to the branch after the scan, the run posts nothing for that PR and asks to be run again.

A run answers at most `max-threads` threads per PR, longest-waiting first, and each model call has the HARNESS_BUDGET_USD cap. A role that does not finish leaves its threads unanswered and fails the run; run it again to retry.

## Coverage gate

`coverage-gate.yml` starts the project's service on the runner at 127.0.0.1, instrumented, and runs the project's integration tests against it. It fails when line or branch coverage is below the project's minimums. The project's production job needs it, so low coverage stops a release. It runs on the runner, not on the deployed stack: a stopped Cloud Run container loses its coverage files.

- **Python:** coverage.py with `branch`, `parallel` and `sigterm` on. The gate stops the service with SIGTERM and combines the data.
- **Node:** c8, which reads V8's own coverage. The service must exit cleanly on SIGTERM (for example `process.on("SIGTERM", () => server.close(() => process.exit(0)))`), or no data is written and the gate fails.

Settings, in `.claude/harness/coverage.json`:

    {
      "language": "python",
      "start": ["app/server.py"],
      "ready_path": "/health",
      "tests": ["python3", "scripts/test_local.py"],
      "url_env": "SERVICE_URL",
      "env": {"SERVICE_TOKEN": "local"},
      "source": ["app"],
      "omit": ["*/tests/*"],
      "minimum": {"lines": 80, "branches": 70}
    }

A service that needs a database adds a `postgres` entry:

    "postgres": {"url_env": "DATABASE_URL", "setup": ["node", "db/migrate.js"]}

The workflow then starts an empty Postgres (image `postgres:<postgres-version>`) on the runner, bound to 127.0.0.1 and thrown away with the job. The gate passes its address in `url_env` to the `setup` command, the service and the tests. `setup` is optional and runs once before the service starts, for example to apply migrations; if it fails, the gate fails and `setup.log` is in the report. Each run starts from an empty database, so the tests create the data they need. Without the entry no database is started. Run outside the workflow, a gate with a `postgres` entry fails, because no database was started.

`start` is what follows the interpreter. The service must read its port from `PORT`. The tests get the service's address in `url_env`, plus anything in `env`; don't put secrets there. `ready_path` is any path that answers once the service is up. `ready_seconds` (default 30) and `test_seconds` (default 1200) are optional. Unknown or invalid settings fail the gate.

Both minimums must be met. A file with no branches counts as 100% for branches, and the summary says so. If the tests fail, coverage isn't judged and the gate fails. The run summary shows both totals and, per file, the lines that did not run; the full report is kept as the `coverage-report` artifact.

How deep it goes: a branch is one decision, such as an `if` taken and not taken. Neither tool checks each part of `a and b` separately or combinations of branches. coverage.py doesn't count a one-line `x if c else y`; c8 does count ternaries and `&&` / `||`. Coverage shows which code the tests ran, not what they checked. Line coverage includes code that runs at startup, such as imports, so the branch minimum is the stricter of the two.
## References

[Claude Code plugins](https://code.claude.com/docs/en/plugins) · [Claude project subagents and preloaded skills](https://code.claude.com/docs/en/sub-agents) · [Claude CLI flags](https://code.claude.com/docs/en/cli-reference) · [Reusing workflows](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows).
