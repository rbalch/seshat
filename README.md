# Seshat

<img src="docs/images/seshat-logo.jpg" alt="Seshat" align="right" width="220">

Seshat is a CLI for people and coding agents to agree on a feature, track the work, and verify the result.

## How it will work

1. **Agree on the feature.** Review a specification PR with examples, runnable checks, and a record of what passes today.
2. **Let agents work.** Agents plan, build, review, and run the checks. Follow progress in the terminal and inspect what still needs work.
3. **Review one implementation PR.** See what changed, which approaches the agents tried, how the results compare with the baseline, and what still needs human judgment.

The ledger records recurring findings in separate files so agents can work in parallel. On the third independent sighting, agents assess whether they can turn an agreed rule into a repeatable check.

## Try local task tracking

From the Seshat checkout, run `uv sync` and then `uv run seshat tasks`. To use the CLI in other repositories, run `uv tool install .` from this checkout. Python 3.13 or newer and Git are required.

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
seshat tasks
seshat task show D-01 --json
```

Use `seshat task submit` and `seshat task approve` to record review. After merging the work yourself, use `seshat task integrate` with the landed commit ID. Only then can builders claim dependent tasks. The CLI checks ancestry. The orchestrator still needs to verify what the commit contains.

[Task commands and lifecycle](features/tasks/spec.md) · [Acceptance checks](features/tasks/README.md) · [Project vision](docs/vision.md)

The first release covers local tasks. Agent dispatch, automated ledger updates, and the live dashboard remain planned work.
