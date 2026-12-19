# Ledger results

All 16 scenarios pass. The starting CLI passed one. The other three feature suites still pass.

Each finding has its own Git file. Seshat counts distinct mistakes across features. Reviewers decide which reports share a cause and whether a written rule applies. The CLI runs both proof examples separately from the approved comparison.

The first review caught two issues. A missing branch hid other tasks, and a Git error could include a local path in a report. Seshat now keeps task actions visible and rejects proof paths outside the project before asking Git to look them up.

In a disposable project, the installed skill led to a warning at two mistakes and a request for a check at three. We reused a JSON validator. Both normal test discovery and the feature report confirmed that it rejected progress text before a JSON object and accepted the object alone. The trial used sample output.

## PR #33 review clarification

Every control on the branch must pass before a feature can be ready, even when the feature has no findings for that rule. An open investigation also blocks readiness, even if both proof examples pass. Link the new finding after repairing the check or dismiss a false alarm with a reason.

The report previously skipped inherited controls and treated investigations as advice. We recorded these as two distinct mistakes under `control-readiness`. The report now checks all controls while keeping finding text and `next` actions specific to the feature. The new regression tests leave the original acceptance suite and baseline intact.
