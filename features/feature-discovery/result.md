# Feature discovery results

All 16 scenarios pass. The starting CLI passed three. All 42 scenarios in the five earlier suites and all 116 project tests pass. Ruff reports no issues in `src` or `tests`. A full scan gives the same seven findings in earlier acceptance files as the base.

Both views read one base revision from local Git refs and compare committed files with the saved baseline. They keep discoveries separate from task records. A base result hides finished work while preserving unfinished tasks and PR checks. Only the review workflow closes a linked feature.

Review caught three cases. A remote name can contain a slash. A closed feature can hide a missing base error. An unrelated path can contain bytes outside UTF-8. Regression tests cover each fix. The last case triggered a warning about keeping independent actions visible. The earlier fix kept other tasks visible when a branch went missing.

## Manual trial

In a fresh session, the installed skill identified one feature ready to start and another with an existing epic. The reviewer checked that branch, noted that the trial had no GitHub remote and left the choice to the user. No new branch or task store appeared. Both views fit a 32-column terminal with color off.

Before starting this implementation, we checked the fetched base against GitHub, inspected local work and confirmed there was no open implementation PR.
