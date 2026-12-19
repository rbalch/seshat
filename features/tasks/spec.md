# Local task management and dashboard

**TL;DR** A developer can see who owns each task, what stage it has reached, and what blocks it from any worktree in the same clone. One orchestrator per feature records assignments, review outcomes, and integration. A dependent task becomes ready only after every prerequisite passes review and lands on its epic branch.

## What the developer sees

`seshat tasks` groups all open features by name, with tasks in ID order and counts by stage. Show the task ID, title, owner, stage, and outstanding dependencies. For example, after a reviewer approves RS-01 but before it lands, a builder sees this snapshot.

```text
rust-support   1 approved · 1 blocked
RS-01   Cargo manifest      builder-1   approved   awaiting integration
RS-02   Container build     —           blocked    needs RS-01
```

Use Rich to highlight stages and blockers. Keep IDs, stages, and blockers readable without color and at 80 columns. Wrap long titles. Show a clear empty state when no features are open.

- `seshat tasks --feature rust-support` shows just that feature, even after closure.
- `seshat task show RS-02` gives a builder the complete brief, current owner and stage, dependency status, and any review or handoff notes.
- Both views accept `--json`. Return the same facts as plain JSON without styling or progress messages. An empty dashboard returns `{"features":[]}`.

## Plan as work unfolds

Register a feature with `seshat feature create rust-support --branch epic/rust-support`. The local epic branch must exist. Registration leaves Git branches and files untouched.

The planner calls `seshat task create --feature rust-support --brief -` once per task, passing JSON on standard input. Each brief stands alone. For example, after creating RS-01, the planner can add this task.

```json
{
  "id": "RS-02",
  "title": "Container build",
  "goal": "Build the generated Rust app in its development container.",
  "scope": "Install the Rust toolchain. Leave Python images unchanged.",
  "checks": ["Run cargo build in the container and expect exit 0."],
  "references": ["features/rust-support/spec.md#container"],
  "depends_on": ["RS-01"]
}
```

Require every field. Allow an empty dependency list. Task IDs must be unique across the clone so short commands stay unambiguous. Dependencies must already exist in the same feature. Reject invalid briefs and duplicate IDs without overwriting anything.

## Record the work

The commands below follow `seshat task`. Owner means the assigned builder. Review notes identify the reviewer separately.

| Command | Required stage | Result |
| --- | --- | --- |
| `claim RS-01 --owner builder-1` | Ready | Building. Only one concurrent claim can succeed. |
| `submit RS-01` | Building | In review |
| `reject RS-01 --reviewer r1 --reason "Missing package name"` | In review | Building again, with the same owner and the correction |
| `approve RS-01 --reviewer r1` | In review | Approved, awaiting integration |
| `integrate RS-01 --commit <sha>` | Approved | Done once the commit passes the branch check |
| `reassign RS-01 --owner builder-2 --reason "Builder offline"` | Building, in review, or approved | Building with the new owner. Keep the reason and require a fresh review. |
| `cancel RS-01 --reason "Scope changed"` | Any unfinished task | Canceled. Retain the reason and keep dependents blocked. |

Claims never expire. A session ending does not release a task. The orchestrator records review and integration after they happen. Seshat does not dispatch agents, review code, or merge branches in this feature.

For integration, resolve the supplied commit and check that the local epic branch contains it using [Git’s ancestry check](https://git-scm.com/docs/git-merge-base). Record the full commit ID. Reject a missing commit, missing branch, or wrong branch without changing task state. The orchestrator must supply the actual landed commit, including the new ID after a squash. Ancestry alone cannot prove the commit implements the task.

Derive ready or blocked for unclaimed tasks from the current dependencies. List every unfinished prerequisite and flag cancellations. To replan, use `seshat task dependencies RS-02 --replace RS-01 RS-03` or `--remove RS-01`. Only allow edits on ready or blocked tasks. Reject cycles, unknown IDs, and cross-feature links.

Keep the feature open when the last task finishes. The planner may add follow-up work after verification. Only `seshat feature close rust-support` removes it from the default view. Require all tasks to be done or canceled. Keep closed records readable and reject edits.

## Local state and errors

Store task briefs and execution state separately under `seshat/` in [Git’s common directory](https://git-scm.com/docs/git-rev-parse). Linked worktrees share records. Separate clones start empty. Keep local state out of commits, even with `git add -A`. Treat brief content as data and never run commands from it.

Serialize conflicting writes and validate against current state before saving. A rejected command exits nonzero, explains the problem on stderr, and leaves records unchanged. Successful commands exit zero. Report missing or corrupt data explicitly. Never show a broken store as an empty project.

## Acceptance scenarios

Run these against a disposable Git repo with two linked worktrees and two features. Use the public CLI and compare terminal output with JSON after each change.

1. **Visibility.** Start empty. Add RS-01 and RS-02 as above and a task in another feature. Both worktrees show both groups. Filtering shows only the selected group. Check the full brief and the narrow, colorless display.
2. **Review.** Claim RS-01, submit, reject, correct, resubmit, and approve. RS-02 stays blocked throughout. Attempt integration before approval and verify rejection.
3. **Integration.** Supply a commit reachable only on the builder branch. Expect failure. Land it on the epic branch and retry. RS-01 now shows done and RS-02 ready.
4. **Recovery.** Race two claims on RS-02 from separate worktrees. Exactly one wins. Restart the CLI. Verify the owner persists, reassignment needs a reason, and a new owner must repeat review.
5. **Replanning.** Cancel a prerequisite. Its dependent stays blocked. Replace it with an unfinished task, then remove that dependency. Check that the blocker changes and finally clears. Reject a cycle without losing prior state.
6. **Closure.** Reject early closure. Finish the work, add a follow-up, then finish it. Confirm the feature stays visible until explicit closure. Check that the other feature remains visible.
7. **Isolation.** Verify no task records appear in Git status or the index after staging all files. Check a fresh clone starts empty. Reject duplicate IDs, missing dependencies, and malformed briefs without changing the dashboard.
