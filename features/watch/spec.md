# Follow work from a second terminal

During PR #36, one task covered the entire feature. The developer could see “building” for most of the run without knowing what the agent was doing. Run `seshat watch` in another terminal to see the latest update, follow review and checks, and tell when someone needs your input.

## Live view

Open a read-only Textual dashboard with all open features. Use the full terminal for side-by-side panels. Keep the active filter and key hints visible.

```text
SESHAT   All features                              a clear filter   q quit
Needs you   export · PR #41 awaiting review

Tasks                                           Checks · orders
orders  O-2  building   alex    6m               7 passed  1 failed  0 blocked
  Testing refunds · 2m ago                       test_refund · 3cbd827
orders  O-3  blocked    needs O-2
export  E-1  done       sam                      Recent activity
                                                 14:08  O-2  Testing refunds
                                                 14:04  O-2  alex claimed
```

- Refresh within two seconds of a local change, including changes in another worktree. Keep selection by ID. Let arrow keys move through work and Enter show details. Stack panels when narrow. Pair the logo colors with text and symbols. Render user text literally.
- `--feature NAME` filters every panel. Show the name, how many other features the filter hides and how to clear it, even with no matches. Press **a** to clear it. **q** restores the terminal. Never carry filters into a new session.
- Mirror the feature states in `tasks`, including PR numbers. Show completed work on request with **h**. When feature discovery is available, reuse its ready, existing-work and completed states. Keep local work visible without discovery.
- Show task ID, title, owner, stage, time in stage, blockers and the latest update with its age. Never infer that an agent stopped from silence. Show unknown times for old records.

## What drives the display

Keep timestamps, updates, decisions and recent events local to the clone. Preserve old stores. Capture successful task transitions, review corrections, PR handoffs and check results as they happen, even while the dashboard is closed. Show the latest 50 events in the selected scope, newest first. Rejected commands produce no events.

- A builder runs `seshat task update O-2 --owner alex --message "Testing refunds"`. Only accept a nonblank message from the recorded owner during building. Keep the stage, its start time and review notes intact. After reassignment, keep old messages in history only. Teach the skill to report meaningful milestones, especially before long checks and when work changes direction. No timers or transcripts.
- Put only explicit developer decisions and PRs awaiting human review under **Needs you**. The agent records a request with `seshat feature decision orders --id rounding --request "Choose a rounding rule"` and clears it with `--resolve` in place of `--request TEXT`. Keep requests separate by feature and ID. Keep task dependencies, agent reviews and check failures in their own panels.
- For registered work, show the latest acceptance counts and unmet IDs from `feature verify`, `diff` or `report` on its epic branch. Label the revision and run time. Mark dirty runs and results from an older branch tip as stale. Distinguish no run and a broken run from a passing result. Store no raw logs. Preserve existing command output, exit codes and readiness rules.

## Inspection and safety

`watch --json` prints one unstyled snapshot and exits. Keep the `features` and tasks from the task view. Use ISO 8601 timestamps in UTC and null for missing data.

| Field | Contents |
| --- | --- |
| Task `stage_since` and `update` | Stage start time and latest update with `message` and `at` |
| Feature `verification` | `revision`, `counts`, `unmet` IDs, `at`, `stale`. For a broken run show a short `error` in place of results. |
| `filter` | Selected `feature` and count of `hidden` features |
| `attention` | Feature, kind (`pr` or `decision`) and PR URL or request |
| `events` | Feature, `action` (use the command verb for task changes), time `at` and relevant details |

Watching never writes, starts work, runs project code or contacts GitHub. Never present a broken store as an empty project. Show the error and retry in the live view. In JSON mode return a nonzero exit and an error object.

**Manual trial.** Leave the dashboard open beside a builder. Inspect a correction, a failing check, a decision and a PR. Resize from full width to 60 columns without color. Check selection, filter visibility, scrolling and terminal restoration. Confirm a fresh agent using the installed skill sends useful updates without exposing private details.
