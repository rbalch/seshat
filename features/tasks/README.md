# Running the task checks

[Feature spec](spec.md) · [Starting results](baseline.json)

From the repo root, run `python3 features/tasks/acceptance.py`. The runner uses the first `seshat` on PATH. To select a local build, run `python3 features/tasks/acceptance.py .venv/bin/seshat`. Use Python 3.13 or newer and Git. The runner needs no Python packages.

Each scenario starts in a temporary Git repo with two linked worktrees. The runner creates local commits and deletes the temporary directory on exit. It never pushes. The fixture check tests the setup separately from the seven feature scenarios.

| Exit | Meaning |
| --- | --- |
| 0 | Every check passed |
| 1 | A check failed or raised an error |
| 2 | The fixture passed but the CLI was unavailable. All seven scenarios remain untested. |

## Output assumptions for the first run

The checks expect `tasks --json` to return a `features` list. Each feature has a `name` and a `tasks` list. Each task has an `id`, a `stage` such as `in_review`, and an `owner` when claimed. The text checks look for the task ID, stage, owner, and any blocker on one line for the short sample titles. If the display or JSON layout changes, review the parsing in `snapshot`, `stage`, and `Acceptance.check` against the spec.

For the first experiment, also inspect the dashboard in a narrow terminal. Check that a long title wraps and you can still identify the owner and blockers without color. Record any human intervention between approvals in the implementation PR.
