# Seshat

<img src="docs/images/seshat-logo.jpg" alt="Seshat" align="right" width="220">

Seshat helps you and your coding agent agree on what a feature should do, then check whether it works. You describe the change in your own words. The agent turns your examples into checks you can run before anyone writes the implementation.

As the work progresses, you can see who owns each task, what’s waiting on review, and which behaviors still fail. When a fix breaks something that used to work, Seshat shows you both changes, even if the total number of passing checks stays the same.

**How it works**

1. **Agree on the outcome.** Review a short spec, runnable examples, and the first set of results together in one PR.
2. **Follow the work.** Your agent plans and builds the feature. Run `seshat watch` in a second terminal to follow updates, decisions and checks.
3. **Review the result.** One implementation PR explains the decisions, shows the before-and-after results, and flags anything that still needs your judgment.

<br clear="right">

## Install and update Seshat

You need Git, uv and Python 3.13 or newer. Run `uv tool install .` from the root of the Seshat repo to install the CLI.

To update your uv copy, run `make update` from the same directory on `develop`. Make runs `git pull --ff-only` and stops if the pull fails. It then runs `uv tool install --force --refresh-package seshat .` so uv picks up code changes even when the version stays the same.

A Nix dev shell may put its own copy first on your `PATH`. Run `command -v seshat` to see which copy your shell uses. `make update` leaves Nix pins unchanged.

## Test Seshat

Run `make test` from the repo root to run all cases in `tests/` with eight pytest workers.
Use `uv run pytest` for a serial run. To run one case, use
`uv run pytest tests/test_watch.py::test_live_store_error_and_recovery`.
Run feature checks separately with `seshat feature verify NAME`.

## Start a feature

In a trusted Git project with at least one commit, run `seshat init`. This adds the project skill for Codex and Claude Code. Use `--client codex` or `--client claude` to install just one. Setup leaves existing custom skills alone and reports conflicts.

Open a new agent session in that project and describe the change.

**Codex**

```text
$seshat Let me export the filtered orders as CSV. Keep the current sort order.
```

**Claude Code**

```text
/seshat Let me export the filtered orders as CSV. Keep the current sort order.
```

The agent drafts examples, runs them against the starting code, and prepares a spec for review. After approval, ask it to resume the feature by name. The agent handles planning and review. The CLI tracks tasks and measures results. The CLI does not start agents on its own.

## Watch work live

Run `seshat watch` for the whole project or `seshat watch --feature orders` for one feature. The dashboard reads local changes every second. It never fetches Git refs, runs project checks or claims tasks.

**Interactive Watch checks GitHub.** It uses `gh pr view` for visible features awaiting review when you open Watch, when a review appears and every two minutes after a check. Press **g** to check now. Watch skips checks in progress. The strip above the keys shows each PR’s status and when Watch last checked it.

Watch closes local tracking only when GitHub confirms that the linked PR merged at the full head commit you reviewed and the same review still applies. A squash merge can have a different merge commit. Press **h** to see the merged PR. Watch leaves tracking open if the PR is open, closed without merging, or merged at a different head. If a check fails, check your GitHub CLI installation and access, then press **g** to retry.

For a local, read-only snapshot, `seshat watch --json` returns the same data as `seshat progress --json`. Neither contacts GitHub. `progress`, `tasks` and `next` also stay local.

**Last** shows the latest feature result on the fetched base. With a filter it shows the last task that landed on that feature’s branch. **Now** and **Ready to start** stay visible while you browse. All times use UTC. The dot marks the latest task activity. The arrow marks your selection.

Use **↑** and **↓** to select work. Press **Enter** for notes, checks and recent activity, then **Enter** again to return. Use **Page Up** and **Page Down** to scroll. Press **h** for history, **a** to clear the filter and **q** to quit.

## Resume in a fresh session

Run `seshat progress` to see open work and specs ready to implement. For one feature, try `seshat progress --feature orders`. Add `--json` for full records. Each view prints once. It never fetches, runs checks or claims tasks.

**Needs you** lists open decisions and PRs awaiting review. Each task shows its owner, stage, blockers and last update. The check summary comes from the last `feature verify`, `diff` or `report` on the registered branch. A stale run included local edits or used a different revision. Recent activity shows the last 50 events that match the filter.

Linked worktrees share this history. A fresh clone can still show merged specs. Run `seshat tasks` for a short task list or `seshat next` for next steps.

Seshat reads the last fetched `origin/HEAD`. To choose a different base, run `git config seshat.base refs/remotes/origin/develop`. Without either ref, Seshat shows local work only. A missing configured ref raises an error and leaves local work visible.

A complete spec on the base can start. If a local or fetched epic already exists, inspect its commits and PR first. A result on the base marks work complete. Unfinished tasks still appear with a conflict warning, and linked PRs still need a merge check. Use `seshat tasks --all` for history or `seshat tasks --feature NAME` for one feature.

| Command | What it does |
| --- | --- |
| `seshat feature start NAME` | Creates an epic branch from a clean, committed spec or returns the registered branch. Switch to that branch to work. |
| `seshat next --feature NAME` | Shows owners, blockers, and the next actions for this feature. |
| `seshat feature report NAME` | Reruns checks on the epic branch and prints Markdown for review. It leaves the PR and merge to the caller. |
| `seshat feature review NAME --pr URL --commit SHA` | Records the published PR and its head in the clone. |
| `seshat feature close NAME --merged-pr URL` | Closes local tracking after you confirm the linked PR merged at the recorded head. |
| `seshat feature reopen NAME` | Restores an early close on the original branch with the same tasks and review history. |

Add `--json` for agent use. See the [handoff contract](features/orchestration/spec.md) for readiness conditions.

## Work through PR feedback

After a ready report, publish the implementation PR and record its URL and head with `feature review`. The review command only checks local records and Git. Run `seshat tasks` to see **awaiting review** and the PR number. Use `seshat next` to see the URL and any other work.

Give your agent a change in chat or ask it to address comments on that PR. A new task ends the wait. After the work lands or the branch tip changes, run a fresh report, update the same PR and record its new head. Keep new requirements and their test results separate from the agreed comparison.

On resume, the agent checks GitHub for a merge at the recorded PR head, including for squash merges. If it cannot confirm both, tracking stays open. For an older feature that closed too soon, confirm its PR is still open before using `feature reopen`. Use plain `feature close NAME` for work without a PR. See the [review workflow](features/review-feedback/spec.md).

## See a real comparison

From this checkout, try the feature checks.

```sh
uv run seshat feature diff tasks
uv run seshat feature diff verification
uv run seshat feature diff orchestration
uv run seshat feature diff ledger
uv run seshat feature diff review-feedback
uv run seshat feature diff feature-discovery
uv run seshat feature diff progress
uv run seshat feature diff watch
uv run seshat feature diff watch-prs
uv run seshat feature diff project-tools
uv run seshat progress
```

The `diff` commands compare current behavior against the original results. `progress` shows local tasks and specs on the base. Add `--json` to any of them for scripts or agents.

### Check earlier suites together

In a trusted Seshat checkout, pass the feature under review first. The tool leaves it out and runs a fresh `feature diff` for each other feature with a `result.md`. Each suite runs project code with your permissions. To limit the run, list the completed features you trust after the first name.

```sh
uv run seshat tool run check-earlier-suites -- fast-tests
uv run seshat tool run check-earlier-suites -- fast-tests tasks verification
```

The second command checks only tasks and verification. The tool names failed and blocked cases, continues after a broken comparison and prints totals. It exits nonzero if any check fails, blocks or cannot run. Run `uv run seshat feature diff NAME` for details.

## Find and run project tools

Run `seshat tool list` from anywhere in a worktree. The folder under `.seshat/tools/` gives each tool its name. To share an existing migration check, for example, commit `.seshat/tools/check-migrations/tool.toml`.

```toml
description = "Check migrations for incompatible changes."
when = "Before submitting a database schema change."
command = ["python3", "scripts/check_migrations.py"]
```

```sh
seshat tool show check-migrations
seshat tool run check-migrations
seshat tool run check-migrations -- --since main
```

**Run tools only in trusted checkouts.** A tool can change files with your permissions. Seshat starts the command at the Git root without a shell. It passes arguments after `--` unchanged and preserves input, output, errors and exit status.

`show` lists the command and its pass and fail counts. Linked worktrees share counts by tool name. A fresh clone starts at zero. Seshat saves no arguments or output. Add `--json` to any tool command except `run`. The `list`, `show` and `retro` views only read local files.

### Spot work worth repeating

During review, look for steps that would save time or prevent mistakes on other inputs. Check for an existing tool or script first. Record only examples with a result someone can check. Skip routine edits, guesses and private details.

```sh
seshat tool observe --brief - <<'JSON'
{
  "activity": "prepare-pr",
  "feature": "refunds",
  "goal": "Prepare a PR from verified results",
  "steps": ["Read the report", "Find the open PR", "Revise its description"],
  "inputs": ["feature", "PR number"],
  "variation": "Update the open PR after feedback",
  "evidence": "features/refunds/result.md"
}
JSON
seshat retro --json
```

Reuse the activity name across features. To correct a mistake, run `seshat tool dismiss ID --reason TEXT` and add a replacement if needed. Commit the new files under `.seshat/observations/`. Each dismissal keeps the original and excludes it from the count.

`seshat retro` includes uncommitted records. Three tasks on one feature count once. An activity moves from `collecting` to `candidate` at three distinct features. A tool with the same name takes priority as `available`. Repair any damaged record before relying on counts.

After integration and checks, the lead agent assigns one fresh agent to review the work before the final report. The reviewer can recover earlier examples from results or commits, cite each source and compare what changed. Most work needs no record. Tool ideas never delay the feature.

**Retro tools need one PR.** During a retro or when resuming work, the agent can start a tool on its own once three distinct features on the fetched base show the same need. It checks for existing commands and proposals first. It revisits a rejection only with new evidence.

The agent writes the spec, records the baseline, builds the tool and runs the checks in separate worktrees. You review one PR with the examples, spec, code, permission limits and results. You decide whether to merge. The [one-PR rule](src/seshat/skills/seshat/SKILL.md#one-pr-for-a-retro-tool) replaces the separate spec approval in the [original project tools spec](features/project-tools/spec.md) for these tools only. Running `seshat retro` alone still only reads local records.

## Turn review findings into checks

Run `seshat findings` to look up prior mistakes and corrections. Reviewers can record one finding at a time with `seshat finding record --brief -`. Commit the resulting file under `ledger/findings/` to share it across clones. Use `seshat finding dismiss ID --reason TEXT` to keep a false alarm on file and exclude it from the count.

`seshat next` reads the registered branch's committed ledger. It warns on the second distinct mistake under a written rule. On the third, the agent reuses or adds a project check in the same PR. It records the decision under `ledger/controls/`. Advice and proposed policies stay separate.

In a trusted checkout, run `seshat control verify RULE` to test the check against a bad example and a good one in your working tree. The feature report checks every control on the branch, even when the current feature has no findings for that rule. It runs proofs separately from the original comparison. A broken control or an open investigation blocks readiness. After a repair, link the finding in the control decision. Dismiss false alarms with a reason. See the [ledger spec](features/ledger/spec.md) for the JSON fields, examples and exit codes.

## Write checks by hand

Run `seshat feature draft export`. Edit `features/export/spec.md` and replace the starter in `acceptance.py` with one Python unittest method per promise. Use assertions for unmet expectations and `self.skipTest(reason)` for blocked checks. Unhandled exceptions signal a broken run.

```sh
seshat feature verify export
seshat feature baseline export
# Implement the change, then compare it to the saved baseline.
seshat feature diff export
```

Only run checks you trust. Seshat runs project code in a child process with your permissions. It never overwrites a baseline. Commit the spec, checks, and starting results together. A changed spec or check file requires review before results can be compared. See the [verification contract](features/verification/spec.md) for exit codes and report fields.

## Track tasks by hand

The CLI tracks tasks across worktrees in one clone. It stores briefs and progress in separate fields in a local SQLite database under Git’s common directory. No task files enter your commits. A new clone starts empty.

In a Git repo with an existing `epic/demo` branch, try the following commands.

```sh
seshat feature create demo --branch epic/demo
seshat task create --feature demo --brief - <<'JSON'
{
  "id": "D-01",
  "title": "Document the first build",
  "goal": "Help a new contributor build the app.",
  "scope": "Add setup instructions to README.md.",
  "checks": ["Follow the steps in a clean clone and confirm the build succeeds."],
  "references": ["README.md"],
  "depends_on": []
}
JSON
seshat task claim D-01 --owner builder-1
seshat task update D-01 --owner builder-1 --message "Testing the steps in a clean clone"
seshat progress --feature demo
seshat task show D-01 --json
```

Only the current owner can send updates while building. If a choice needs a person, record the request and ask them directly. Seshat keeps the request local. After they reply, save the answer.

```sh
seshat feature decision demo --id setup --request "Choose the first setup example"
seshat feature decision demo --id setup --resolve --answer "Start with Linux"
```

Use `seshat task submit` and `seshat task approve` to record review. After merging the work yourself, use `seshat task integrate` with the landed commit ID. Only then can builders claim dependent tasks. The CLI checks ancestry. The orchestrator still needs to verify what the commit contains.

[Task commands and lifecycle](features/tasks/spec.md) · [Acceptance checks](features/tasks/README.md) · [Project vision](docs/vision.md)
