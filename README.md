# Seshat

<img src="docs/images/seshat-logo.jpg" alt="Seshat" align="right" width="220">

Seshat is a CLI for people and coding agents to agree on a feature, track the work, and verify the result.

## How it will work

1. **Agree on the feature.** Review a specification PR with examples, runnable checks, and a record of what passes today.
2. **Let agents work.** Agents plan, build, review, and run the checks. Follow progress in the terminal and inspect what still needs work.
3. **Review one implementation PR.** See what changed, which approaches the agents tried, how the results compare with the baseline, and what still needs human judgment.

The ledger records recurring findings in separate files so agents can work in parallel. On the third independent sighting, agents assess whether they can turn an agreed rule into a repeatable check.

## Project status

Seshat is in design. The planned Python CLI will work without a model or API key. People will get a terminal dashboard, and agents such as Codex and Claude Code will get the same data as JSON.

[Read the vision and first experiment](docs/vision.md)
