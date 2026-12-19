# Feature verification and progress

A developer or agent can run one feature's agreed checks, save the starting results once, and see exactly which promises now pass or have regressed. Every command works from a Git worktree, including a fresh clone with no task records.

## Interface

| Command | Effect |
| --- | --- |
| `seshat feature verify NAME` | Run the current suite and show counts, scenario IDs, outcomes, and evidence for unmet checks. No baseline required. |
| `seshat feature baseline NAME` | Run the suite and create `features/NAME/baseline.json` once. Include the starting commit, spec and check file identities, and scenario outcomes. Never overwrite a baseline. |
| `seshat feature diff NAME` | Rerun the suite against the working tree. Show each starting and current outcome, improved and regressed IDs, and remaining gaps. Leave the baseline alone. |

Support `--json` for all three. Return one JSON object with feature, revision, scenarios keyed by ID, counts for passed/failed/blocked, and evidence. Diff adds the starting revision, starting outcomes, improved IDs, and regressed IDs. Errors in JSON mode return an error object. Terminal output uses Rich with color-independent labels.

Verify and diff exit 0 only when every current check passes, 1 for failures, and 2 for incomplete runs or invalid input. Failures take precedence over skipped checks. A successful baseline write exits 0 even when scenarios fail or skip. A broken suite or fixture cannot create a baseline.

## Check contract

Use the existing tasks convention. A trusted repository provides `features/NAME/spec.md` and `acceptance.py`. The latter defines a Python unittest class named `Acceptance`. Each test method is one stable ID. The runner sets the module's `CLI` to the absolute Seshat executable and runs the suite in a separate process at the worktree root. An optional `FixtureCheck` must pass first and does not count as a promise. Keep incidental output out of the report. A skip means blocked and carries its reason. Allow a bounded runtime and report runner failures explicitly.

Compare by ID. A move to passed counts as an improvement. A move away from passed counts as a regression. Any other nonpassing result still needs work. Refuse to compare if either agreed file changes, the baseline is malformed, or the IDs differ. Pin the original tasks suite without changing its recorded outcomes. File identities detect drift in the spec and entry script. Reviewers still check the baseline, imported helpers, and product code.

## Acceptance

1. Run from a subdirectory with passing, failing, and skipped cases. Check both report formats, counts, and exit status.
2. Record a baseline with unmet checks. Reject a second write and preserve the original bytes.
3. Fix one case and break another. Detect both changes even though the pass count stays flat. Rerun after fixing both.
4. Reject changed specs, changed suites, or missing scenario IDs.
5. A bad fixture, a missing suite, and an empty suite cannot yield success or create a baseline.
6. A suite with only blocked work reports why and exits 2. Reject paths outside the feature directory.

Manual review covers readability in a narrow terminal. The existing tasks suite must still run on its own.
