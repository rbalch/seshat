# Cut full test time by at least half

Run `make test` from the project root. It must finish the full pytest suite in **at most half the previous median time** and keep every existing test. Prefer running independent cases at the same time. Choose the method and level of concurrency from measurements.

## Run the tests

- `make test` runs every case under `tests/` once, including new cases. Show the summary and identify failures. Return a nonzero status if any test fails, collection breaks or the run cannot finish.
- Keep `uv run pytest` serial by default. A developer can still run one case with `uv run pytest tests/test_watch.py::test_live_store_error_and_recovery`. Document both commands in the README.
- Keep Seshat's feature checks separate. Leave their runner, baselines and results alone.

## Keep every test

The [starting list](test-ids.txt) records all 184 pytest IDs at `78a4bc7`, including each parameter case. Check that pytest still collects every original ID and that the full run passes each collected case exactly once. Adding a case cannot offset a missing one. Report missing IDs by name.

Leave existing tests and fixtures unchanged unless a case cannot run safely alongside others. First try running that case separately. If an edit proves necessary, make the smallest change that preserves the setup, assertions and timing. Review `git diff 78a4bc7 -- tests/` and explain each edit and why the runner alone could not solve the problem.

For example, [Watch](../../tests/test_watch.py) starts a fake `gh` that sleeps for 60 seconds. The test gives it 250 ms before cancellation. Let that timeout expire in real time. Other tests can run during the wait. Preserve the one-second refresh and the 1.1-second recovery wait too.

Never shorten a wait, fake elapsed time, skip a case, mark a failure as expected, retry a failure to get a pass or reuse old results to meet the target.

## Show the speedup

1. Use clean worktrees for `78a4bc7` and the candidate on the same machine. Use the same Python version, permissions and resource limits. Install each revision's locked dependencies and warm up each command once.
2. Alternate five pairs of runs. Time `uv run pytest -q tests` on the starting revision and `make test` on the candidate. Measure elapsed time from command start to exit, including startup and cleanup. Run no other suites alongside them.
3. Record the machine, revisions, test counts, all times and both medians in the feature result. Every run must pass. Investigate any failure or stall and repeat the full trial after a fix. Never drop a slow run. The candidate median must be at most 50% of the starting median.

Check speed during review so machine load cannot break routine tests. In a disposable copy, remove one case and add a different one. Confirm the check names the missing case. Restore it, force an assertion to fail and confirm `make test` reports it and exits nonzero.

## Starting evidence

On a Linux Xeon w7-2595X with Python 3.13.12, pytest reported 17.24 seconds for one serial run. Five runs with eight workers took 3.50–4.17 seconds, with a median of 3.90. One run with twelve workers failed the Watch initial layout check. The slow `gh` case stalled in a restricted sandbox and passed outside it.
