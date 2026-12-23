# Clear merged PRs from watch

After I merged #43, `seshat watch` showed both “Completed watch” and “Review PR #43”. I want the review request to disappear once GitHub confirms the merge, even while I leave the terminal open.

## Check the PR

- When interactive Watch opens, check each visible feature awaiting review. Check again every two minutes while it waits. Check new reviews as they appear. Respect the feature filter. Press **g** to check visible reviews now. Skip checks already in flight.
- Use `gh pr view` on the linked PR. Keep the one-second local refresh and controls responsive. Quit stops polling. Never merge a PR, change a branch, fetch Git refs or run project checks.
- Show the PR number, check in progress, last outcome and age of the check. Show the next check when space allows. Keep each result with its own PR. Keep open decisions visible.

| GitHub reply | What Watch does |
| --- | --- |
| Open | Keep the review under **Needs you**. |
| Merged at the reviewed commit | Close local tracking, remove the review request and show the merge in history. |
| Merged at a different commit | Explain that the PR head changed. Leave tracking open. |
| Closed without merging | Say so and leave tracking open. |
| Missing gh, timeout, bad reply or no access | Show that the check failed. Leave tracking open and allow retry. |

Verify the PR URL and compare the full final PR head with `review_commit`. Squash merges can have a different merge commit. Before writing, check that the same review still applies and enforce the existing `feature close --merged-pr` rules. Ignore late replies after a new task, branch change, new review or another close. A result on the fetched base alone cannot confirm a merge.

Only interactive Watch gains permission to check GitHub and close a verified review. Keep `watch --json`, `progress`, `tasks` and `next` local and read-only. Preserve the agent’s check when resuming work. Update the guide and skill to explain this exception to the [Watch](../watch/spec.md) and [review](../review-feedback/spec.md) rules.

## Finish with the Peach interface cleanup

Keep the gold timeline, selection and teal decision panel. Mark the review card **Needs you**. Place a slim PR status strip just above the keys.

```text
▏ PR #43  Open                     Checked 15s ago   Next check in 1:45
[↑↓] move  [Enter] details  [h] history  [g] check PR  [q] quit
```

Use bold peach (`#FFB090`) for bracketed keys and the PR label, ivory (`#FFF1D2`) for actions and a dark warm strip (`#2D2120`). Show **[g]** only with a review to check and **[a]** only with a filter to clear. Keep hints accurate in history and details. Shorten labels or wrap between actions at 60 columns. Keep brackets and status words without color.

## Try it

In a disposable clone with a simulated PR, leave Watch open through a two-minute check. Switch the reply to merged and press **g**. Confirm the request clears, history retains the PR and restarting Watch makes no further call for it. Repeat with two reviews, a filter, an open decision and a slow reply. Resize from 112 to 60 columns and check the footer with and without color. Quit during a check and confirm the terminal returns promptly.
