# Earlier suite results

All six checks passed at `3fcf9ab`. All six failed at the start because the
tool did not exist. None regressed. All 184 pytest cases passed. Ruff passed on
`src`, `tests`, the tool and its acceptance file.

The tool calls `seshat feature diff` once per suite. It uses each feature's
`result.md` to find completed work and leaves the current feature out. An
explicit list lets the caller limit which code runs. The tool checks the whole
list first. It names failed and blocked cases and keeps going if a comparison
breaks. The final count separates those errors from known test outcomes.

The default run matched the individual comparisons across ten earlier suites.
All 122 scenarios passed. The README example for tasks and verification
passed all 13. The retro now lists `check-earlier-suites` as available.
The tool leaves publication and readiness decisions to the caller.
