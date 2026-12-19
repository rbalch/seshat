# Keep the feature open through PR review

The agent closed the ledger feature when it opened PR #33. When the developer requested two fixes, the agent could no longer add tasks or rerun the report. Keep the same feature and implementation PR through every round of feedback.

## What the developer sees

After a ready report and publication, the agent runs `seshat feature review ledger --pr https://github.com/rbalch/seshat/pull/33 --commit SHA`. This records the implementation PR and its head locally. It never publishes, merges or closes anything.

- `seshat tasks` shows **awaiting review** and PR #33 beside the open feature. JSON includes the URL in `pr`, the full head ID in `review_commit` and a boolean `awaiting_review`.
- `seshat next` shows `await_review` with the PR URL instead of repeatedly requesting a report. Preserve independent work. Both views stay local and read-only.
- Accept a review handoff only for an open feature with at least one landed task, no unfinished tasks and the current registered branch tip. Repeating the same handoff is safe. Reject a different PR or stale commit without changing the record. Share it across linked worktrees and keep it out of Git.

## Address feedback

The developer can give feedback in chat or say “Address the feedback on PR #33.” Read GitHub comments on request. Treat an explicit developer request as approval for that change. Fix clear issues within scope from other reviewers. Ask before expanding scope for someone else or guessing at unclear requests. Continue independent work.

Create ordinary follow-up tasks with references to the request. Check for existing work first. Keep completed tasks and their review history intact. A new task ends the wait. Keep the PR link. Show the usual task actions, then `report` once work finishes. A changed branch tip also requires a new report. Never resume waiting on stale evidence.

Add regression tests, seek independent review, integrate fixes and rerun the agreed checks and project tests. In `features/NAME/result.md` and the same PR, distinguish new requirements and their test results from the original comparison. Preserve the agreed spec, checks and baseline. Record review findings under the ledger rules. Refresh the PR and repeat the handoff at its new head.

## Close or recover

In the next Seshat session, the agent checks linked PRs on GitHub. It confirms the PR merged and compares the PR's final head with `review_commit`, even for squash merges. Only then does it run `seshat feature close NAME --merged-pr URL`. Leave tracking open if GitHub is unavailable, the PR closed without merging or the head differs. No background polling.

The CLI checks local records. For linked features, reject plain close, a different URL or a stale handoff. Closing keeps the PR link and removes the feature from the default view.

Keep manual close for features without a linked PR. For a feature closed early under the old workflow, confirm the PR is still open and run `seshat feature reopen NAME`. Restore the original branch and task history without switching branches or resetting work. Reject a missing branch or a confirmed merge. Keep closed history readable. Existing clones must retain their records.

## Manual trial

Use the installed skill in a fresh session in the same clone. Give one change in chat, repeat it in a PR thread and include a new policy suggestion from a reviewer. Confirm one follow-up task, a decision request for the policy, a regression test and updated evidence on the same PR. Resume once before merge and once after. Check that the agent closes only after merge. Use a test PR or simulate GitHub responses.
