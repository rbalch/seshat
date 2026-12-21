# Progress results

All 21 scenarios pass. The baseline passed two and failed 19. No checks regressed. All 58 scenarios across the six earlier suites and all 133 project tests pass. Ruff passes on `src` and `tests`. A full scan reports the same seven findings in older acceptance files as on `develop`.

## Decisions and review

- Keep progress in the clone’s SQLite store. Record a task change, any newly ready dependents and the event in one transaction. Keep old dates unknown. Use the order of writes to break time ties.
- Filter open work before selecting 50 events. Keep current updates, decisions and the last branch check available beyond that limit. Save counts and unmet IDs with outcomes. Leave runner output out of history.
- Review caught incomplete events that could interrupt display and edits during a run that could leave a result looking fresh. Both views now check the records before printing. Progress checks for edits before and after the run. The new command messages also avoid echoing free text.

## Field trial

On this feature, the builder sent a milestone before the clean comparison and another when switching to the existing display worktree for the trial. We paused the README example for a local trial decision while work continued on the skill and earlier suites. A fresh agent with no chat history read `seshat progress --feature progress` there at 60 columns with color off. It found the owner, latest update, open guide decision and all 21 passing checks without help.

We used the reader’s suggestion to lead the resume guide with `seshat progress` and show the filter for a known name. We recorded the answer and confirmed the request left the attention list. The reader also flagged lost indentation and old notes that sounded current. Wrapped updates now keep their indent and finished tasks say “Last update.” The display test sets both dimensions because Rich can otherwise fall back to 80 columns.
