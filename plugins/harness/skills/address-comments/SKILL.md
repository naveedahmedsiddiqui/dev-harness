---
name: address-comments
description: Use when the user asks to address, answer or handle review comments on a pull request, or on all open pull requests. Starts the project's address-comments workflow on GitHub.
---
# Address comments

This starts a GitHub run that answers the open line comments on a PR. Each thread gets a reply: fix, explain or push back. Fixes arrive as one new PR into the original PR's branch. It only runs when someone asks.

1. Work out the PR number from the request. If the user means every open PR, leave it out. If it isn't clear which they mean, ask.
2. Start the run from the project folder:

       gh workflow run address-comments.yml -f pr=<number>

   For every open PR, leave out `-f pr=<number>`.
3. Find the run with `gh run list --workflow address-comments.yml --limit 1` and give the user its link. Say that the replies will appear in the PR's threads.

Don't answer the threads yourself, resolve them, or merge the fix PR. If the workflow doesn't exist in this project, say so and point to "Answering review comments" in the harness's docs/intent-automation.md.
