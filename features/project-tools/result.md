# Project tools

All 18 scenarios pass, up from two at baseline. None regressed. All 104 scenarios in nine earlier suites passed. One pytest run stalled while the feature suites ran. A separate run passed all 184 tests. Ruff passed on `src` and `tests`. The full scan still flags seven issues in the original tasks, verification and orchestration acceptance files.

## Decisions and review

- Each worktree supplies its own commands. Linked worktrees share only run totals in a separate SQLite file under Git’s common directory. Counting never creates a task store or changes a tool’s output or exit code.
- Review found that a binary count broke JSON output. Both views now reject damaged counts. A later run leaves the damaged row intact. Four regression cases failed before the fix and passed afterward.
- This second finding triggered the `invalid-store` warning. Progress checks saved event fields and times. Tool views check both counts before printing. Test damaged records in both output modes when changing either reader.
- Observations and dismissals each get a new file. The retro counts distinct features after dismissals. It never changes readiness.

## Manual trial

A fresh reviewer started with one Orders observation and recovered Export and Refunds from older results. The reviewer skipped the coding task. On a simulated fetched base, the reviewer drafted a separate preview tool with seven runnable checks. All seven failed as expected on the missing tool. The draft left publication to the caller, who needs permission and must check for an open PR before creating one.

With an equivalent command, an open proposal or a prior rejection, the reviewer avoided a duplicate draft. Orders stayed ready. Both installed skills matched the source. The plain output and trial draft contained no private details.

## Retro

Eight features have checked earlier suites. The suite list grows with each feature. The README lists individual commands, but no project command totals their results. The observations cite each result file. A future proposal could reuse `feature diff` and keep the choice of trusted suites with the caller. This change adds no such tool.
