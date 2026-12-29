# Learn project tools from repeated work

A developer or agent can find and run a project's tools from any worktree. During review, flag a procedure worth reusing. At the end of a feature, one agent looks for enough evidence to propose a new tool. Most work needs no record.

## Learn the shape of a tool

Suppose three features needed help preparing a PR.

| Feature | What happened | What we learned |
| --- | --- | --- |
| Export | Prepared a new PR from a verified report | The feature identifies the report. |
| Refunds | Revised an open PR after feedback | Check for an existing PR before creating one. |
| Orders | A developer wanted to see the text first | Preview can stand alone. Publishing needs permission. |

Three tasks on Export count once. The reviewer on Orders can find both earlier examples in Git even if nobody flagged them at the time. A retro might propose a preview tool and leave publication to the caller. The examples should explain each input, default, option and limit.

## Find and run tools

Keep one directory per tool in the current worktree. For example, `.seshat/tools/check-migrations/tool.toml` could wrap an existing script.

```toml
description = "Check migrations for incompatible changes."
when = "Before submitting a database schema change."
command = ["python3", "scripts/check_migrations.py"]
```

| Command | Behavior |
| --- | --- |
| `seshat tool list` | Return `tools` in name order with each directory name as `name`, plus `description` and `when`. An empty project has no tools. |
| `seshat tool show NAME` | Return those fields, the command and local run counts under `runs` with `passed` and `failed`. |
| `seshat tool run NAME -- --since main` | Run from the Git root. Append arguments after `--` literally. Allow a bare run. Pass through stdin, stdout, stderr and the exit code. |

Require nonblank description and usage text and a nonempty command array of nonblank strings. Use Seshat identifiers for names. Reject unknown tools, invalid manifests, path traversal and symlinks in the discovery path. For a lookup failure, name the tool in the error. Report launch errors on stderr with a nonzero exit. Only run tools in trusted checkouts. Launch the argument array directly without shell expansion. A tool has the caller's permissions.

Share counts across linked worktrees of this clone by tool name. Start both counts at zero. Count exit zero as passed and other exits as failed. Keep only counts locally, leave the tool's result intact if counting fails, and never commit routine runs, arguments or output. The tool itself may change files.

## Keep only useful observations

During code review, flag a procedure only if different inputs could plausibly call for the same steps, the result can be checked and reuse could save effort or prevent a mistake. Preparing fixtures might qualify. Choosing an algorithm rarely will. Look for an existing tool or project command first. Skip routine code edits, speculative ideas and anything needing private details. No quota or command capture.

Use `seshat tool observe --brief -` with one JSON object on stdin. Return the saved record with a fresh `id`.

```json
{
  "activity": "prepare-pr",
  "feature": "refunds",
  "goal": "Prepare a PR from verified results",
  "steps": ["Check the report", "Find the open PR", "Revise its description"],
  "inputs": ["feature", "PR number"],
  "variation": "Update the existing PR after feedback",
  "evidence": "features/refunds/result.md"
}
```

Require all fields. Use identifiers for activity and feature, nonblank text for goal, variation and evidence, a nonempty list of steps and a list of inputs that may be empty. List entries must be nonblank strings. Cite evidence another reviewer can inspect. Treat it as data. The agent checks its meaning and reuses a stable activity name across features.

Write each observation to its own `.seshat/observations/ID.json` without overwriting anything or editing an index. For a mistake, `seshat tool dismiss ID --reason TEXT` adds a separate record with a new `id`, the observation ID as `target` and a nonblank `reason`. Keep the original. Add a replacement observation if needed. Concurrent dismissals stand together and exclude the target once. Reject unknown targets and invalid input without writing. Refuse symlinks in the record path.

## Run one retro per feature

`seshat retro` reads this worktree's records, including uncommitted additions. In JSON mode return `activities` keyed by activity with the original `observations`, `dismissals`, sorted distinct active `features`, their `count` and a `status`. Use `collecting` below three and `candidate` from three onward. An existing tool with the same name takes precedence as `available`. Recompute after corrections and merges. Report damaged records by file and withhold counts until repaired.

All commands above except `run` support text output and `--json`. In JSON mode print one object on stdout. Return zero on success and a nonzero status with `error` in JSON on failure. List, show and retro stay local and read-only. They never execute project code, fetch, call a model or contact GitHub.

Update the guide and installed skill. The orchestrator assigns one fresh agent to review the feature after integration and checks, before the final clean report. The CLI never launches agents.

1. Read the spec, task briefs, review notes, recorded decisions, checks, diff and earlier observations. Use available evidence. Leave gaps explicit. A retro can end with no changes.
2. Compare procedures by goal and steps. Recover missed examples from earlier results or commits and cite each source. Correct duplicates or mismatched activity names as needed. Commit useful observations with the feature. Never hold up readiness for a tool idea.
3. At three distinct features, compare what stayed fixed, what varied and what still needs judgment. Check for equivalent tools under other names, scripts and open or declined proposals. Prefer reuse. Skip weak candidates. Revisit a rejection only with new evidence.
4. On resume, check for candidates on the fetched base, including ones that reached three through parallel merges. Only use evidence that has landed there. For a worthwhile gap, draft a separate `tool-ACTIVITY` feature from that base. Check branches and PRs first. Reuse an existing proposal. If another agent publishes first, stop and inspect it. Never overwrite another draft.
5. Use the [normal spec workflow](../verification/spec.md) in a separate worktree. Cite the examples, expected benefit, interface, exceptions, permission limits and alternatives. Include runnable acceptance checks and the starting baseline. Open one spec PR only when authorized. Otherwise leave the draft local. Wait for approval before building the tool.

Keep `features/`, the review ledger, readiness rules and local task history as they are. This feature adds no MCP server, shell monitoring, automated publication or extra required PR for the original feature.

## Manual trial

Give a fresh reviewer the three examples above in a disposable project. Supply only the Orders observation and two older result files. Include an unrelated coding task. Check that the reviewer finds the missing examples, ignores the coding task and justifies preview and update behavior in a separate spec with checks and a baseline. Repeat with a matching command, an open proposal and a declined proposal. Confirm the agent avoids duplicate work and leaves the original report ready. Inspect the installed skill, plain text output and draft for private details.
