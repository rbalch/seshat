# Seshat vision

A developer should be able to describe a feature, agree on how to tell when it works, and leave agents to build it. When the developer returns, one pull request should show what changed, what the agents tried, and what still needs a human decision.

The test for Seshat is whether people spend less time directing agents and repeating review comments while still getting the behavior they asked for.

## Two pull requests per feature

[Tools that come from a retro](../src/seshat/skills/seshat/SKILL.md#one-pr-for-a-retro-tool) are the exception. The agent can start the work and bring the spec, working tool and test results to the developer in one PR. The developer decides whether to merge.

### 1. Agree on the outcome

The developer and an agent work through examples, scope, constraints, and things to leave alone. They turn that conversation into a specification PR. For each promise, the spec gives a runnable check or describes what a person needs to inspect.

Run the checks against the starting revision and record the results. A new feature can have failing checks at this point. Keep them separate from the checks that protect existing behavior so the team can merge the spec before the feature exists.

For example, suppose we want `new-project` to support Rust. The spec might include these checks. The results below illustrate one possible run.

| Promise | How to check it | Start | Finish |
| --- | --- | --- | --- |
| A user can create a Rust project | Request one and inspect its Cargo manifest | Fails | Passes |
| The project builds | Run `cargo build` in the generated project | Blocked | Passes |
| The project catches a broken rule | Introduce a known violation and confirm the expected check rejects it | Blocked | Passes |
| Python remains the default | Generate a project without selecting a language and run its Python tests | Passes | Passes |

At the start, project creation fails. The two checks that need a generated project cannot run yet. That gives the agent a clear first step. Three new behaviors pass at the end, and one existing behavior still works. The counts tell us which promises we can demonstrate. They say little about effort remaining.

The developer approves the outcome. Agents can choose the implementation, break it into tasks, and write unit tests as they go.

### 2. Review the result

Once the spec merges, one orchestrator owns the plan and task assignments for that feature. It dispatches builders, assigns independent reviewers, integrates changes, and runs the feature checks again. Agents can work in parallel without opening a PR for every task.

The orchestrator keeps task briefs, assignments, and live progress in local files that Git ignores. A new session in the same checkout can resume the work. Other machines can fetch the spec, checks, and ledger through Git. A fresh clone won’t include the live task list.

The orchestrator can change the plan as it learns. If every task closes but the generated Rust project still fails to build, it investigates and adds work. If a reviewer discovers that generation overwrites an existing file, the team can add a regression test and record the fix separately from the original promises.

If three attempts in a row make no progress on the same failing check, the orchestrator revises the plan once and tries the new approach. If the check still blocks progress, it asks the developer for help and explains what it tried. Independent work continues.

The implementation PR compares the same agreed checks at the starting and final revisions. It includes the decisions that shaped the result, attempts that changed the plan, ledger entries and new controls, regressions, and any manual checks the developer still needs to perform.

Agents may add evidence. They cannot silently drop a requirement, weaken a check, or change the baseline to claim success. If the spec conflicts with itself or the team needs a decision outside its scope, the orchestrator pauses the affected work and explains why.

## What future agents need to know

Keep the approved spec, checks, ledger, and a short summary in Git. The spec explains what we wanted and why. The summary explains what we built, which decisions shaped it, and where the result differs from the original plan. Link to the implementation PR for detailed evidence and review notes.

For example, record why Rust and Python projects share the same governance checks. Leave out the sequence of tasks that moved the files. Future agents should be able to understand the decision without mistaking old assignments for current work.

## One CLI for people and agents

Seshat will start as a Python CLI. Codex and Claude Code are the first clients. We want to be able to add Pi later. Skills handle planning, judgment, and agent dispatch. The CLI records facts, runs checks, and builds reports without calling a model. A person or CI can run the same checks independently.

The terminal is where a developer can follow the work without interrupting an agent. These command names illustrate the intended experience.

| Command | What it shows |
| --- | --- |
| `seshat tasks` | Who owns each task, what is ready, and which dependencies block progress |
| `seshat watch` | A live view of tasks, reviews, verification, and decisions that need attention |
| `seshat feature verify rust-support` | Results for each promise, with evidence for failures and reasons for blocked checks |
| `seshat tasks --json` | The same task data for agents and scripts |

Use Rich for snapshots and Textual for the live dashboard. Draw the colors from the Seshat logo. Pair color with text and symbols so the display still works in a narrow pane or without color. Keep JSON free of terminal styling.

## A ledger that learns during the work

Each finding gets its own file and unique ID. Parallel workers can record observations without editing a shared counter. Seshat derives finding counts from the ledger and task status from the local work records.

1. Record a review finding, the evidence, and the correction. Reuse an existing linter or test when it already covers the problem. Keep matters of taste advisory.
2. When a checkable problem recurs, link the sightings and warn later builders. Repeated runs against the same mistake count once.
3. On the third independent sighting, the orchestrator checks for an existing control. For an agreed rule, it records the decision, adds a check, and proves the check rejects a bad example and accepts a good one. If the finding suggests a new policy, the final PR asks the developer to decide.

The aim is to spare the next reviewer the same correction. Track false alarms and repeated findings so we can tell whether a control helps.

## First experiment

Try the workflow on a small feature before building the full orchestrator. Start with `seshat tasks` and a sample plan where one task depends on another. Agree on examples for blocked, ready, and completed work. Verify that the terminal and JSON agree as the dependency changes. Restart Seshat and confirm the dashboard still shows the current tasks. Check that Git ignores the task files throughout the run.

Use the spec PR and one implementation PR. Let agents perform the steps manually where Seshat has no command yet. Record every time the developer has to intervene between approvals, why it happened, and whether the final report lets them verify the result without reading agent transcripts.
