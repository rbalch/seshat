# Watch PR checks

All 11 scenarios pass, up from one at baseline. Ten improved and none regressed. All 93 scenarios in the eight earlier suites and all 159 project tests pass. Ruff passes on `src` and `tests`. A full scan still flags seven issues in the original tasks, verification and orchestration acceptance files.

## Decisions and review

- Only interactive Watch calls `gh pr view`. Each visible review gets a 15-second timeout and a two-minute wait after each reply. Press **g** to retry sooner. Local snapshots stay read-only.
- Check the exact PR URL and full head SHA. Under the store lock, check the branch, review and latest handoff event again, then apply the usual close rules. The event distinguishes two handoffs at the same head. Watch never uses the squash commit or a result on the base as proof.
- The strip shows the selected review first. Decisions for open features come first in the teal panel. As with manual close, closing a feature removes its requests from live progress.
- The first version dropped a check from the display on a local read error while its worker kept running. Independent review caught a duplicate lookup on recovery. Watch now cancels workers as their reviews leave the view. The new regression test failed before the fix and passed after it.

## Terminal trials

In a disposable repository with a simulated GitHub CLI, Watch checked an open PR again after two minutes. After the reply changed to merged, **g** cleared the request and history kept PR #43. Restarting Watch made no further call.

With two reviews and an open decision, the filter limited checks to one PR. Clearing it started the slow second check. Pressing **g** retried only the first. The decision and key hints stayed visible when resizing from 112 to 60 columns with color on and off. Quitting during the slow check stopped the child process and restored the terminal in under a second.
