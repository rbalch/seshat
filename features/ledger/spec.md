# Turn repeated review findings into project checks

Fix the first mistake. Warn builders on the second. On the third, the orchestrator adds or reuses a check in the same implementation PR. Only an approved spec or written project rule that covers the case can authorize enforcement.

## Record a finding

The reviewer searches `seshat findings` for a matching rule, then sends one JSON object like this to `seshat finding record --brief -`.

```json
{
  "feature": "export", "rule": "clean-json", "occurrence": "export-banner",
  "kind": "checkable", "source": "features/export/spec.md",
  "evidence": "export --json printed Loading before the object.",
  "correction": "Send progress to stderr."
}
```

Give each report a unique `id` and its own `ledger/findings/ID.json` with those fields. Keep records in Git, separate from local task history. Parallel writers need no shared counter. Reject incomplete records without writing. Keep raw logs and private details out.

| Kind | Reviewer action |
| --- | --- |
| `checkable` | Cite the written rule in `source`. Count distinct mistakes toward promotion. |
| `covered` | Cite the existing test or lint rule in `source`. Investigate why it missed the mistake. |
| `policy` | Describe the proposed rule for the developer in the PR. Repetition grants no authority. |
| `advisory` | Keep advice for context. Never enforce it. |

Only checkable findings count toward promotion. The reviewer assigns the same occurrence to reruns or reports of one shared bug. Three separate mistakes in one feature count as three. Count across features by rule. `seshat finding dismiss ID --reason TEXT` marks a false alarm, retains the report and reason, and updates counts. Keep any existing control until review.

## Act during work

Read the registered branch's committed ledger in `seshat next`. Keep independent task actions and never write or run checks. For rules with findings in this feature, add one action per rule with its `rule` and `count`.

- At two, `warn`. The orchestrator includes the warning and earlier corrections in relevant builder briefs.
- At three or more, `promote`. Reuse or extend an existing check if possible. Otherwise write a project test or lint rule. No extra approval or PR for an agreed rule.
- After promotion, stop warning and promoting. Use `investigate` for a new mistake that escaped the control. Link the new finding when the agent repairs the control.

The skill guides these decisions. The CLI never calls a model. The orchestrator commits one decision per rule in `ledger/controls/RULE.json`. Include `rule`, `source`, `decision` (why reuse or add), `findings` (supporting IDs), `target` (the project check), and `proof` (a project test file). Link at least three distinct qualifying occurrences. Keep approved specs, acceptance suites and baselines intact.

## Prove the control

In trusted checkouts, `seshat control verify RULE` runs the current working tree's proof. For this first version use Python unittest methods `Proof.test_rejects_bad` and `Proof.test_accepts_good` in a repository file. Exercise the real check. Both must pass. Never run commands from finding text.

`feature report` includes this feature's findings, counts, control decisions, fresh proof results and policy questions in Markdown and JSON. Run proofs separately from the original comparison. Keep existing readiness rules. Advice and open policy decisions alone never block review.

Exit 1 for overdue promotion or a failed assertion. Exit 2 for invalid evidence or a broken, missing or skipped proof. Name the rule and withhold readiness in each case.

Support plain text and `--json`. Return the saved finding on record, `rules` keyed by rule with `count`, `false_alarms` and `findings` on list, and `passed` on proof runs. Return errors and a nonzero exit on invalid input. A fresh clone can list findings and verify controls.

**Manual review.** Follow the installed skill through a third finding. Confirm the agent checks scope, tries reuse, adds the control to normal project checks and presents the proof in the same PR. Inspect both examples and the rule citation. The CLI cannot judge whether two mistakes share a cause or a policy applies.
