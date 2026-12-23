"""Project handoffs. Only start creates state. Next never executes project code."""

import json
import subprocess
from argparse import Namespace

from .controls import review_rules, rule_actions
from .discovery import base_revision, discover
from .repository import _git, require_branch
from .store import run
from .verification import feature_path, validate_baseline
from .workflow import UnknownFeature


def _features(name=None):
    return run(Namespace(group="tasks", feature=name, include_closed=True))["features"]


def task_view(name=None, *, history=False):
    """Combine local history and base evidence without registering discoveries."""
    return _task_view(_features(), name, history)


def progress_view(name=None, *, with_history=False):
    from .progress import snapshot
    from .store import transaction
    from .workflow import dashboard

    with transaction(reading=True) as (db, features):
        rows = dashboard(features, None, True)["features"]
        archive = {} if with_history else None
        data = snapshot(db, _task_view(rows, None, False, archive), name)
        if archive is not None:
            # Never mix closed requests or past events into open work.
            from .progress import enrich, review_sequence

            for row in data["features"]:
                if row["awaiting_review"]:
                    row["review_seq"] = review_sequence(db, row["name"])

            past = [row for row in archive["features"] if name is None or row["name"] == name]
            enrich(db, past)
            data.update(
                history=past,
                base=archive["base"],
                completed=[key for key in archive["completed"] if name is None or key == name],
            )
        return data


def _task_view(features, name, history, archive=None):
    local = {row["name"]: row for row in features if name is None or row["name"] == name}
    result = {"features": []}
    revision = None
    try:
        revision = base_revision()
        rows = discover(revision, local, name)
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        result["error"] = str(exc)
        rows = {}
    if name is not None and not local and not rows and "error" not in result:
        raise UnknownFeature(f"Unknown feature {name}")

    completed = {key for key, row in rows.items() if row["status"] == "complete"}
    if archive is not None:
        archive.update(base=revision, features=[], completed=sorted(completed))
    for feature in local.values():
        if name is not None and feature["closed"] and not history and "error" not in result:
            raise ValueError(f"Feature {name} is closed")
        if history or (not feature["closed"] and (feature["name"] not in completed or feature["pr"])):
            result["features"].append(feature)
        elif archive is not None:
            archive["features"].append(feature)
    visible = [row for row in rows.values() if history or row["status"] != "complete"]
    if visible:
        result["discovery"] = visible
    return result


def _open(name):
    feature = _features(name)[0]
    if feature["closed"]:
        raise ValueError(f"Feature {name} is closed")
    require_branch(feature["branch"])
    return feature


def _contract(name, revision):
    prefix = f"{revision}:features/{name}/"
    identity = {}
    for key, filename in (("spec_blob", "spec.md"), ("acceptance_blob", "acceptance.py")):
        identity[key] = _git("rev-parse", "--verify", prefix + filename)
    validate_baseline(json.loads(_git("cat-file", "blob", prefix + "baseline.json")), identity)


def start(name):
    feature_path(name)
    branch = f"epic/{name}"
    try:
        existing = _open(name)
    except UnknownFeature:
        pass
    else:
        _contract(name, "refs/heads/" + existing["branch"])
        return {"feature": name, "branch": existing["branch"], "created": False}
    if _git("status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("Commit the approved spec and start from a clean worktree.")
    head = _git("rev-parse", "HEAD")
    _contract(name, head)
    if _git("for-each-ref", "--format=%(refname)", f"refs/heads/{branch}"):
        raise ValueError(f"Branch {branch} already exists. Inspect it before using feature create.")
    _git("branch", "--no-track", branch, head)
    try:
        run(Namespace(group="feature", action="create", name=name, branch=branch))
    except Exception as exc:
        raise ValueError(
            f"Created {branch}, but registration failed. Inspect before retrying: {exc}"
        ) from exc
    return {"feature": name, "branch": branch, "created": True}


PRIORITY = (
    "integrate",
    "review",
    "investigate",
    "promote",
    "warn",
    "plan",
    "claim",
    "replan",
    "continue",
    "blocked",
    "report",
    "await_review",
    "check_existing",
    "start",
)
ACTIONS = {
    "approved": "integrate",
    "in_review": "review",
    "building": "continue",
    "ready": "claim",
    "blocked": "blocked",
}


def next_actions(name=None):
    actions = []
    errors = []
    view = task_view(name)
    if "error" in view:
        errors.append(view["error"])
    for row in view.get("discovery", []):
        if row["status"] in {"ready", "check_existing"}:
            action = "start" if row["status"] == "ready" else "check_existing"
            actions.append({"feature": row["name"], "branch": "epic/" + row["name"], "action": action})
    for feature in view["features"]:
        context = {"feature": feature["name"], "branch": feature["branch"]}
        try:
            actions.extend({**context, **row} for row in rule_actions(feature["name"], feature["branch"]))
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            errors.append(f"{feature['name']} ({feature['branch']}): {exc}")
        tasks = feature["tasks"]
        unfinished = [t for t in tasks if t["stage"] in ACTIONS]
        if feature.get("awaiting_review"):
            actions.append({**context, "action": "await_review", "pr": feature["pr"]})
        elif not unfinished:
            action = "report" if any(t["stage"] == "done" for t in tasks) else "plan"
            actions.append({**context, "action": action})
        for task in unfinished:
            deps = {k: v for k, v in task["dependency_stages"].items() if v != "done"}
            action = "replan" if "canceled" in deps.values() else ACTIONS[task["stage"]]
            actions.append(
                {
                    **context,
                    "id": task["id"],
                    "title": task["title"],
                    "owner": task["owner"],
                    "action": action,
                    "waiting_on": deps,
                }
            )
    result = {"actions": sorted(actions, key=lambda a: PRIORITY.index(a["action"]))}
    if errors:
        result["error"] = "\n".join(errors)
    return result


def report(name, cli):
    """Check readiness against the registered branch, even after a restart."""
    from .repository import integrated_commit
    from .verification import measure

    feature = _open(name)
    branch = feature["branch"]
    if _git("branch", "--show-current") != branch:
        raise ValueError(f"Run this report on the registered branch {branch}.")
    _contract(name, "HEAD")
    revision = _git("rev-parse", "HEAD")
    verification, code = measure("report", name, cli)
    reasons = []
    rules, proof_code = review_rules(name, revision, reasons)
    if (
        _git("branch", "--show-current") != branch
        or _git("rev-parse", "HEAD") != revision
        or _open(name) != feature
    ):
        raise ValueError("Branch or task state changed during verification. Retry the report.")
    if verification["dirty"] or _git("status", "--porcelain", "--untracked-files=normal"):
        reasons.append("Commit or set aside outstanding edits before review.")
    if code:
        reasons.append("Resolve remaining verification gaps.")
    tasks = feature["tasks"]
    if not any(task["stage"] == "done" for task in tasks):
        reasons.append("No task has landed yet.")
    for task in tasks:
        if task["stage"] == "done":
            try:
                integrated_commit(branch, task["commit"])
            except ValueError as exc:
                reasons.append(f"{task['id']}: {exc}")
        elif task["stage"] != "canceled":
            reasons.append(f"{task['id']} is {task['stage']}.")
    data = {
        "feature": name,
        "branch": branch,
        "ready": not reasons,
        "reasons": reasons,
        "tasks": tasks,
        "verification": verification,
        "rules": rules,
        "policy_questions": [
            {"rule": rule, "id": row["id"], "proposal": row["correction"]}
            for rule, entry in rules.items()
            for row in entry["findings"]
            if row["kind"] == "policy" and "dismissed" not in row
        ],
    }
    return data, max(code, proof_code, int(bool(reasons)))


def _literal(text):
    """Keep free text in the report on one line and out of Markdown markup."""
    import re

    clean = "".join(ch if ch.isprintable() else " " for ch in text)
    return re.sub(r"([\\`*_<>{}\[\]#|~])", r"\\\1", clean)


def _ledger_lines(rules):
    if not rules:
        return
    yield ""
    yield "### Review findings"
    for rule, entry in rules.items():
        yield ""
        yield f"#### {_literal(rule)}"
        yield ""
        yield f"Project count {entry['count']} · False alarms {entry['false_alarms']}"
        yield ""
        for row in entry["findings"]:
            label = "Policy decision" if row["kind"] == "policy" else row["kind"]
            finding = f"{label} · {row['id']} · {row['occurrence']} · {row['evidence']} {row['correction']}"
            if "source" in row:
                finding += " · " + row["source"]
            if "dismissed" in row:
                finding += " · Dismissed — " + row["dismissed"]
            yield "- " + _literal(finding)
        if entry["action"]:
            yield "- Next step — " + entry["action"]
        if control := entry["control"]:
            yield "- Decision — " + _literal(control["decision"])
            yield "- Rule source — " + _literal(control["source"])
            yield "- Linked findings — " + _literal(", ".join(control["findings"]))
            yield "- Check — " + _literal(control["target"])
            proof = entry["proof"]
            status = "passed" if proof["passed"] else _literal(proof["error"])
            yield f"- Proof — {_literal(control['proof'])} · {status}"
            for method, outcome in proof.get("examples", {}).items():
                yield f"  - Proof.{method} · {outcome}"


def markdown(data):
    checks = data["verification"]
    lines = [
        f"## {_literal(data['feature'])} — {'Ready for review' if data['ready'] else 'Work remains'}",
        "",
        f"Branch: {_literal(data['branch'])}",
        "",
    ]
    lines.extend(f"- {_literal(reason)}" for reason in data["reasons"])
    lines.extend(
        [
            "",
            "### Verification",
            "",
            f"{checks['starting_revision'][:8]} → {checks['revision'][:8]}",
            "",
            "| Scenario | Before | Now |",
            "| --- | --- | --- |",
        ]
    )
    for key, status in checks["scenarios"].items():
        lines.append(f"| {_literal(key)} | {checks['before'][key]} | {status} |")
    lines.extend(_ledger_lines(data.get("rules", {})))
    lines.extend(["", "### Work and review", ""])
    for task in data["tasks"]:
        row = f"- {task['id']} · {_literal(task['title'])} · {task['stage']}"
        if task["owner"]:
            row += " · " + _literal(task["owner"])
        if task["commit"]:
            row += " · " + task["commit"][:10]
        lines.append(row)
        lines.extend("  - " + _literal(note) for note in task["notes"])
    return "\n".join(lines)
