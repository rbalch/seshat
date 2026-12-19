"""Project handoffs. Only start creates state. Next never executes project code."""

import json
from argparse import Namespace

from .repository import _git, require_branch
from .store import run
from .verification import feature_path, validate_baseline
from .workflow import UnknownFeature


def _features(name=None):
    return run(Namespace(group="tasks", feature=name))["features"]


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


PRIORITY = ("integrate", "review", "plan", "claim", "replan", "continue", "blocked", "report")
ACTIONS = {
    "approved": "integrate",
    "in_review": "review",
    "building": "continue",
    "ready": "claim",
    "blocked": "blocked",
}


def next_actions(name=None):
    actions = []
    for feature in [_open(name)] if name else _features():
        context = {"feature": feature["name"], "branch": feature["branch"]}
        tasks = feature["tasks"]
        unfinished = [t for t in tasks if t["stage"] in ACTIONS]
        if not unfinished:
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
    return {"actions": sorted(actions, key=lambda a: PRIORITY.index(a["action"]))}


def report(name, cli):
    """Check readiness against the registered branch, even after a restart."""
    from .repository import integrated_commit
    from .verification import measure

    feature = _open(name)
    branch = feature["branch"]
    if _git("branch", "--show-current") != branch:
        raise ValueError(f"Run this report on the registered branch {branch}.")
    _contract(name, "HEAD")
    verification, code = measure("diff", name, cli)
    if _git("branch", "--show-current") != branch or _open(name) != feature:
        raise ValueError("Branch or task state changed during verification. Retry the report.")
    reasons = []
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
    }
    return data, code or int(bool(reasons))


def _literal(text):
    """Keep free text in the report on one line and out of Markdown markup."""
    import re

    clean = "".join(ch if ch.isprintable() else " " for ch in text)
    return re.sub(r"([\\`*_<>{}\[\]#|~])", r"\\\1", clean)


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
