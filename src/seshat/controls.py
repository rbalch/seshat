"""Decide which rules need attention. Only verify and report may run proofs."""

from pathlib import Path

from . import ledger
from .repository import _git
from .runner import run_proof


def _action(rows, count, control, mistakes):
    if control:
        linked = set(control["findings"])
        known = {row["occurrence"] for row in rows if row["id"] in linked}
        if any(row["occurrence"] not in known for row in mistakes):
            return "investigate"
    elif any(row["kind"] == "checkable" for row in mistakes):
        if count >= 3:
            return "promote"
        if count == 2:
            return "warn"
    return None


def feature_rules(name, revision, *, all_controls=False):
    """Keep findings local. Reports also check every control on the branch."""
    rules = ledger.findings(revision)
    controls = ledger.controls(revision)
    for rule in sorted(rules.keys() | controls.keys()):
        group = rules.get(rule, {"count": 0, "false_alarms": 0, "findings": []})
        control = controls.get(rule)
        rows = group["findings"]
        local = [row for row in rows if row["feature"] == name]
        if not local and not (all_controls and control):
            continue
        relevant = rows if all_controls and control else local
        mistakes = [
            row for row in relevant if row["kind"] in {"checkable", "covered"} and "dismissed" not in row
        ]
        entry = {**group, "findings": local, "control": control}
        entry["action"] = _action(rows, group["count"], control, mistakes)
        yield rule, entry, rows


def rule_actions(name, branch):
    revision = _git("show-ref", "--verify", "--hash", f"refs/heads/{branch}")
    return [
        {"rule": rule, "action": entry["action"], "count": entry["count"]}
        for rule, entry, _ in feature_rules(name, revision)
        if entry["action"]
    ]


def _prove(rule, control, rows, revision=None):
    try:
        ledger.validate_control(rule, control, rows)
    except ValueError as exc:
        return {"rule": rule, "passed": False, "error": str(exc)}, 2
    if revision:
        # An ignored local file cannot prove the check in a fresh clone.
        path = Path(control["proof"])
        if not _git("ls-tree", "--full-tree", revision, "--", f":(literal){path.as_posix()}"):
            return {"rule": rule, "passed": False, "error": "Missing committed proof."}, 2
    root = Path(_git("rev-parse", "--show-toplevel"))
    result, code = run_proof(root, control["proof"])
    return {"rule": rule, **result}, code


def verify(rule):
    control = ledger.controls().get(rule)
    if not control:
        raise ValueError(f"No control for {rule}")
    rows = ledger.findings().get(rule, {}).get("findings", [])
    return _prove(rule, control, rows)


def review_rules(name, revision, reasons):
    rules = {}
    code = 0
    for rule, entry, rows in feature_rules(name, revision, all_controls=True):
        rules[rule] = entry
        if entry["control"]:
            proof, status = _prove(rule, entry["control"], rows, revision)
            entry["proof"] = proof
            if status:
                reasons.append(f"{rule}: {proof['error']}")
                code = max(code, status)
        if entry["action"] == "investigate":
            reasons.append(f"{rule} has an unresolved investigation. Repair the check and link the finding.")
            code = max(code, 1)
        elif entry["action"] == "promote":
            reasons.append(f"{rule} needs a project check for {entry['count']} distinct mistakes.")
            code = max(code, 1)
    return rules, code
