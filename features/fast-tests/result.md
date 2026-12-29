# Fast test results

`make test` cut median elapsed time by **74.2%**, from 16.1249 to 4.1613 seconds.
The target was at most 8.0625 seconds. Both commands passed all 184 cases in
each warm-up and each timed run.

## Timing trial

I used two clean worktrees on one Linux x86-64 machine with an Intel Xeon
w7-2595X (26 cores, 52 threads) and Python 3.13.12. I ran `uv sync --locked`
in each and used the same permissions and resource limits. Each row runs
the serial command first, then the parallel command. A monotonic clock
measured seconds from launch through exit. No other suites ran alongside them.

| Run | `78a4bc7` · `uv run pytest -q tests` | `7f4a2fe` · `make test` |
| --- | ---: | ---: |
| Warm-up | 17.0138 | 3.5906 |
| 1 | 16.1249 | 3.6555 |
| 2 | 15.7598 | 4.1613 |
| 3 | 16.2843 | 4.4031 |
| 4 | 15.5826 | 3.6822 |
| 5 | 17.1042 | 4.2548 |
| Median | 16.1249 | 4.1613 |

## Coverage and failures

I chose eight pytest-xdist workers because the spec trial found a Watch
failure with twelve. Only Make requests workers. Direct pytest stays serial.
The target disables worker restarts. `git diff 78a4bc7 -- tests/` showed no
changes. All waits and fixtures remain intact.

All four acceptance checks pass, up from two. None regressed. The probe
matched every collected ID exactly once and confirmed the real 250 ms
timeout. In a disposable copy, replacing one case kept the count at 184
but the check named the missing `tests/test_display.py::test_empty_views`.
After I restored the case, a forced assertion printed its name and failed
the build. A separate collection error also made Make exit nonzero.

Ruff passed on `src` and `tests`. All 122 scenarios in ten earlier suites passed.
