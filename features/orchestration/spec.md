# Resume a feature without chat history

A new session should be able to inspect work, pick up the next safe action, and assemble evidence for one implementation PR. The agent decides what to build and runs the work. The CLI supplies the branch, next actions, and results. It never dispatches a model or publishes a PR.

## Start

From a clean checkout of the approved spec, run `seshat feature start NAME`. Check the committed spec, acceptance suite, and matching baseline before creating `epic/NAME` at HEAD and registering it locally. Leave the current checkout in place. Print the branch so the agent can switch or add a worktree. A repeat start returns the registered branch without resetting it or the tasks. Reject unrelated branch collisions, missing records, or a closed feature. Starting a feature does not confer approval.

## Resume

`seshat next` lists actions across open features. Use `--feature NAME` for one. No writes, test execution, or automatic claims. Include branch and feature, task ID, owner, and outstanding dependencies where applicable. Preserve every independent action. Show integration and review before new claims, then existing work and blockers. Canceled dependencies need replanning. An empty plan needs planning. A finished plan needs a report before the agent can decide whether to close it. The operator can still use `seshat tasks` for detail.

## Report

On the registered epic branch run `seshat feature report NAME`. Rerun the agreed checks and compare them to the baseline. Include local task outcomes, review corrections, handoffs, cancellation reasons, and landed commits. Produce readable Markdown on stdout for the agent to use in the PR. The agent supplies design rationale and manual review notes. Keep task records local.

Only report readiness when every task is done or canceled, at least one landed, the recorded commits are still in branch history, the checkout is clean, and all checks pass. Exit 0 when ready, 1 for unfinished work or failed checks, 2 for a blocked run or invalid input. Do not close or merge automatically.

Support `--json` on all commands. Include `branch` on start, `actions` with `action` and task `id` on next, and `ready`, `tasks`, and `verification` on report. On errors return an error object.

## Handoff for this feature

The implementation branch is `epic/orchestration`. In the same clone, inspect `seshat tasks --feature orchestration --json` and read this spec. Use `uv run seshat` for commands under development. Run the three feature comparisons and unit tests before submitting. Leave both PR merges to the developer.
