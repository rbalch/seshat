# Pick up work without the previous chat

After a week away, a developer or agent can see what changed, what a builder last reported, which checks still need work and which decisions need a person. Record progress as work happens, even when nobody has a terminal open.

## Read one snapshot

Run `seshat progress` for a short summary or add `--json` for the same facts and full records. Both print once and exit. For example, a developer might see this after a review correction.

```text
$ seshat progress --feature orders
Orders    1 other feature hidden
Needs you    rounding    Choose a rounding rule

O-1   Calculate refunds    Alex    Building for 6 min
      Testing discounts. Updated 2 min ago.
O-2   Export refunds       Blocked for 12 min. Needs O-1.

Checks at 3cbd827    14:09    1 passed  1 failed  1 blocked
Failed   test_refund
Blocked  test_export

Recent activity
14:10   Alex updated O-1. Testing discounts.
14:09   Checks ran on 3cbd827.
14:06   Sam requested changes to O-1. Include tax.
```

Use the open work and discoveries from `tasks`. Show task titles, owners, stages, blockers, time in stage and latest updates with their age. Use plain English. Leave unknown times unknown. Silence says nothing about whether an agent stopped. Show recent activity newest first. Render supplied text literally and strip terminal controls from the display.

Use the snapshot fields in the [watch spec](../watch/spec.md#inspection-and-safety). Keep each task’s existing fields and add `stage_since` and `update`. Add `verification` to each local feature. Give `filter` the selected `feature` or null and a `hidden` count of other visible features. Use UTC ISO 8601 times and JSON null for missing data. Include `attention`, `events` and `filter` even when empty. With `--feature NAME`, filter every section before selecting the latest 50 events. This limit applies to the view. Keep pending requests and the latest results even when their events fall outside the view. Show the selected name and count of other features hidden. An unknown filter matches nothing.

Reading progress never writes, fetches, contacts GitHub, claims work or runs checks. Leave an empty clone empty. On a broken store, explain the error and exit nonzero. In JSON mode emit one unstyled object with `error` on failure. Keep existing command formats, readiness rules and exit codes.

## Record local work

Use the existing SQLite store in Git’s common directory. Linked worktrees share it. A separate clone gets no local progress. Preserve earlier tasks, notes and PRs. Never invent events or dates for old records. Upgrade only on a successful write.

- Save each task change and its event in one transaction. Use `feature`, `action` (the command verb), `at`, the task `id` and relevant details such as owner, reviewer, reason or landed commit. Use the same timestamp for the event and any stage changes it causes, including when a dependency clears. Record PR handoffs, decision requests and resolutions, and completed or broken check runs. Rejected commands leave no events. Keep a stable order when times tie.
- A builder runs `seshat task update O-1 --owner alex --message "Testing discounts"`. Require a nonblank message from the current owner while building. Save `message` and `at` without changing the stage, its start or review notes. On reassignment keep earlier messages in history only.
- Request a decision with `seshat feature decision orders --id rounding --request "Choose a rounding rule"`. Resolve it with `seshat feature decision orders --id rounding --resolve`, optionally adding `--answer "Round each line"`. Scope IDs to the open feature. Require nonblank text. Never overwrite an open request or resolve a missing one. Keep the request and any answer in local event history after resolution. Reject `--answer` without `--resolve`.
- Only open decision requests and PRs currently awaiting human review need attention. Include `feature`, `kind` and either `id` and `request` or the PR URL in `pr`. Follow the existing PR handoff rules when follow-up work arrives. Keep agent reviews, dependencies and failing checks separate.

## Remember the last check run

For a registered feature, capture acceptance results from `feature verify`, `diff` and `report` on its registered branch. Never substitute a run from another branch. A run with failures or skips still supplies results. Save the revision, time, counts and unmet scenario IDs with their outcomes. Keep control proofs separate. Use `verification.unmet` for the list of unmet IDs and `verification.outcomes` for their failed or blocked outcomes.

Show no run, a broken run and a passing run distinctly. A broken runner replaces earlier success with a short safe `error` instead of counts. Use `verify`, `diff` or `report` as the event action. Mark a result `stale` if the run included local edits or its revision no longer matches the branch tip. Label stale results in text. Keep logs, assertion text, tracebacks and transcripts out of progress and its history.

## Skill and field trial

Teach the skill to check progress on resume, report milestones and record requests and answers. After implementation, try it on a real feature. Have a builder send a useful milestone before a long check and when the approach changes. Avoid periodic messages. Pause the affected work for a decision and continue independent work. Resume in another worktree without chat history. Check that the developer can identify the owner, last update, outstanding decision and check results at 60 columns without color. Record any intervention and why it was needed. Put lasting decisions in the feature summary and PR.

Leave the approved watch files intact. Watch can reuse this data later. Defer the live dashboard, plan ordering, automatic retries, shared storage and any measure of effort remaining.
