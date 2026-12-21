# Watch after progress

Read this alongside the [watch spec](spec.md). Use the layout below in place of the original screen sketch. Show the most recent completion by default. Press **h** for the rest of the history. Keep the original controls, checks and baseline.

## One screen

Someone returning after a week should see what finished, what people are working on and what can start. Keep all three in view as the selection changes. Give the current work the most space. Show a pending decision or PR review near the top. Use titles and plain status words. Keep IDs visible in the task list. Put branch names, full notes and check details behind Enter.

- **Last** shows the latest task that landed in the selected feature, or the latest completed feature when looking across the project. Say “Integrated” for a task on an epic branch. Say “Merged” only with evidence of a merge. Keep the completion visible after local tracking closes.
- **Now** shows the current task, its owner, latest update, stage and blockers. Show how many other tasks are active and let the reader select any of them. If there is no open work, say so. Keep a feature awaiting review visible even when every task has finished.
- **Ready to start** lists work that can begin. Show waiting work separately with its prerequisite. If several tasks qualify, show the choices without predicting which one an agent will pick. A ready spec means work can start. It carries no assignment.

Show counts for tasks done and feature checks passed. Keep the counts together beside the work they describe. Show stale results, failures and blocked checks in words. Omit the total when it is unknown. Neither count estimates effort or time left.

## Read the same facts

Use the [progress snapshot](../progress/spec.md) for open work. With the same filter, `seshat watch --json` and `seshat progress --json` should return the same data. Share the reader and error handling. Keep one set of local records. A terminal refresh must never run a check or fetch a PR.

For history, reuse the task view with completed work included. Apply the selected feature filter to history too. Use the order in which feature results first appeared on the fetched base to identify the last completion. Cache that order until the base changes. A fresh clone can show the feature name from Git even when it has no local tasks or check runs. If order is unknown, show “Completed” without claiming which came last. Keep local work visible if the base is missing. Never put a closed PR back under “Needs you” just because it appears in history.

## Check the change

1. Compare the two JSON views with and without a filter. Verify that closing a feature removes it from open work and leaves its completion visible on the dashboard. Press **h** to see earlier results.
2. Start with Progress complete, no open work and Watch ready. From the first screen, identify the last completion, whether anyone is working and what could start. Repeat in a fresh clone without local history.
3. During a review correction, show the builder's update and the task it blocks. Let another task start in parallel. Keep the selection stable. Check that a pending decision stays visible until someone resolves it.
4. Repeat at 60 columns without color. Check that the labels still make sense, the counts stay readable and the reader can inspect details without losing their place. Repeat the original live trial.

## Timeline and colors

This example follows the Progress field trial while a decision was open. The builder could still test the handoff.

```text
SESHAT   /   All features                                               Times in UTC

progress

            ╭────────────────────────────────────────╮   ╭────────────────────────╮
20:00  ◉    │ DONE   ·   display                     │   │ PROGRESS               │
       ┃    │ PROG-2  Show progress in plain English │   │ Tasks done      2 of 3 │
       ┃    ╰────────────────────────────────────────╯   │ Checks passed 21 of 21 │
       ┃                                                 ╰────────────────────────╯
       ┃    ╭────────────────────────────────────────╮
20:04  ◉    │ DONE   ·   codex                       │   ╭────────────────────────╮
       ┃    │ PROG-1  Record local progress          │   │ NEEDS YOU              │
       ┃    ╰────────────────────────────────────────╯   │ Pick the first resume  │
       ┃                                                 │ command for the README.│
       ┃    ╭────────────────────────────────────────╮   ╰────────────────────────╯
20:04  ●    │ BUILDING   ·   codex                   │
            │ PROG-3  Try a fresh session            │   READY TO IMPLEMENT
            │ Testing the handoff while the guide    │   watch
            │ waits for a decision.                  │
            ╰────────────────────────────────────────╯

↑↓ select    Enter details    h history    q quit
```

Follow the task list from top to bottom. Place each recorded time beside its task on a vertical timeline. Draw a frame around each task with its title, status and owner. Put the latest update inside that frame. Use a quiet border for completed work and a dotted one for waiting work. Stop the bright line at the latest recorded activity. Give the selected task a tinted background and a visible marker without color. Moving the selection must leave the activity marker in place.

Keep counts and requests in a narrow column on the right. At narrow widths move the request and counts above the list. Use counts without progress bars. Compare the first screen against the same tasks in the plain list.

Use Gold as the starting palette. Give the timeline a gold line (`#E7A347`) and a brighter marker (`#FFDC86`) against a dark background (`#181318`). Give the selected task a bronze frame (`#BC8740`) and a warm tint (`#362719`). Reserve the deep teal box for **Needs you**. Use a `#102A2B` fill, `#358B83` border, `#72DECB` heading and warm ivory text (`#FFF1D2`). Keep the label visible without color.

In the manual trial, move the selection while a decision stays open. Check that the reader can still find the active task and the request. Resolve the decision and confirm the teal box disappears unless another request or PR needs attention.
