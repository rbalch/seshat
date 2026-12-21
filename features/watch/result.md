# Watch results

All 14 Watch scenarios now pass. All 14 failed on the original baseline. No checks regressed. All 79 scenarios in the seven earlier suites and all 146 project tests pass. Ruff passes on `src` and `tests`. A full scan still flags seven issues in older acceptance files.

## Decisions and review

- Watch reads the same progress snapshot every second. Both JSON commands share the same code, including filters and errors. The live view also reads completed tasks in that transaction. Only open work supplies requests and events.
- Follow the first parent of the fetched base and cache the order of first results by revision. Show “Completed” when the order is unknown. A closed local record with a confirmed PR supports “Merged”. Disable Git signature checks so reading history cannot start a verifier.
- We dropped a background read that stalled at startup during testing. The dashboard reads local state on its refresh timer. A slow Git or database read can delay input.
- Review caught a misplaced activity dot after reassignment. Task events now move the dot without changing the stage timer. The layout waits for the list width before scrolling to the selection. Counts wrap between labels.

## Field trial

A fresh clone with the base set to `origin/develop` showed Progress complete, no open work and Watch ready. With no base, the dashboard still showed local tasks. We compared the timeline with the task list and tried history, filters and scrolling.

In a disposable project, a fresh agent used the installed skill to report a review correction and its next check. The update named the missing partial refund case without copying a log. The selected blocked task stayed in place through a parallel claim. The decision remained visible until we resolved it.

At 60 columns with color off, we inspected a failed check and a blocked check, then a passing run and a simulated PR handoff. Closing the feature cleared the request and kept the integrated task visible. A separate terminal trial resized from 128 to 60 columns, opened details and confirmed that quitting restored the original terminal settings.
