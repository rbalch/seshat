# Find work after a spec merges

After pulling the approved `review-feedback` spec, a developer saw no new work in `seshat tasks`. A fresh agent needed the feature name before it could help. Show what can start alongside work already underway.

## Read the base branch

Use the last fetched default branch (`origin/HEAD` in a normal clone). Let projects set `seshat.base` in Git config to an explicit ref such as `refs/remotes/origin/develop`. With neither, show local work only. Never guess from the current checkout. If a configured ref is missing, return a nonzero exit and an error naming it. Keep local tasks and actions visible.

Read committed files under `features/NAME/` from that ref in every worktree. This project treats landing a complete spec on the base branch as approval. Require nonempty regular files `spec.md`, `acceptance.py` and a valid `baseline.json` matching both files as in feature verification. Failing or blocked starting checks are fine. Flag incomplete or mismatched specs with a reason. Keep unrelated work visible.

## Show the next step

| Evidence | `seshat tasks` | `seshat next` |
| --- | --- | --- |
| Complete spec, no local record or epic | Ready to implement | `start` |
| No local record, but a local or fetched `epic/NAME` exists | Check existing work | `check_existing` |
| Local registration, including a custom branch | Existing tasks and review status | Usual actions, including `plan` for an empty plan |
| Nonempty regular `result.md` on the base branch | Complete, hidden by default | No new work |
| Base result but unfinished local tasks | Flag the conflict and show those tasks | Preserve task actions, never suggest a second start |

A base result takes precedence over leftover branches. An epic's own result never marks the project feature complete. Never restart a locally closed feature. Keep local records, PR links and history intact. Leave merge confirmation and local closure to the review workflow. When a registered PR still needs a merge check, preserve that action.

Group unstarted work separately. Support `tasks --all` to include completed and closed features. Allow `tasks --feature NAME` to inspect a single feature, even without registration. Allow `next --feature NAME` for a discovered start or branch check. Keep terminal output and JSON consistent.

In `tasks --json`, keep `features` for local records. Put discoveries in a separate `discovery` list with `name` and `status` (`ready`, `check_existing`, `complete`, `conflict` or `invalid`). Include a `reason` for invalid specs. Omit the list when empty. Keep the existing `next --json` action format with `feature` and `action`. Never offer a start for invalid evidence. After `feature start`, replace the suggestion with the usual `plan` action.

## Boundaries and manual check

Both views work offline. Never fetch, switch branches, execute project checks, register features, create tasks or change local state. Leave prioritization, automatic dispatch and dependencies between features out of scope.

In a fresh session, ask the installed Seshat skill what comes next. Confirm it explains the choices without starting work. Before an authorized start, the agent checks the base revision, existing work and open PRs. For `check_existing`, inspect the branch and PR before deciding how to resume. Check the dashboard in a narrow terminal without color.
