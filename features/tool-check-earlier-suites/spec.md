# Check earlier suites before review

[Discovery](../feature-discovery/result.md) checked 42 scenarios across five earlier
features. [Progress](../progress/result.md) checked 58 across six. [Project
tools](../project-tools/result.md) checked 104 across nine. Eight features record
the same steps. A single command can keep the list current, total the results and
show which checks need attention without mixing in the feature under review.

## Run from a trusted checkout

```sh
uv run seshat tool run check-earlier-suites -- fast-tests
uv run seshat tool run check-earlier-suites -- fast-tests tasks verification
```

The first argument names the current feature. By default, check every other
feature with a `result.md` in this worktree, once in name order. A result marks a
completed feature. Ignore drafts. To limit which code runs, list just the
completed features you trust after the current name. Reject missing or unknown
names, paths, duplicates, the current feature in the list and incomplete
selections before running any checks. Report an empty selection as an error.

Example for the second command when both suites pass

```text
tasks  7 passed  0 failed  0 blocked
verification  6 passed  0 failed  0 blocked
Total  2 suites  13 passed  0 failed  0 blocked  0 errors
```

Use the same fresh comparisons as `seshat feature diff NAME --json`, one at a
time. Name failed and blocked scenarios. Name any suite that cannot produce a
comparison and count it as one error. Continue with the remaining suites.
Count each selected suite once and total only known outcomes. Exit zero only
when all selected checks pass. Keep the current feature's comparison separate.

The caller chooses the suites and must trust their code. Use Python 3 and
Seshat on PATH. The tool runs with the caller's rights. Normal tool counts and
local check history still apply. The tool itself does not fetch, publish, change
baselines or decide readiness. For full evidence run a single feature diff.
Before review, compare the totals with the earlier suites in this repo and
check that the retro lists the tool as available.
