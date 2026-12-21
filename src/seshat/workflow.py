"""Task transitions and views. The caller holds the store lock through the write."""

import re
import subprocess
from argparse import Namespace
from collections import Counter
from graphlib import CycleError, TopologicalSorter

from .repository import branch_tip, integrated_commit, require_ancestor, require_branch, resolve_commit

BRIEF_FIELDS = {"id", "title", "goal", "scope", "checks", "references", "depends_on"}
STATE_FIELDS = {"stage", "owner", "notes", "commit"}
FEATURE_FIELDS = {"name", "branch", "closed", "pr", "review_commit", "tasks"}
COMMIT_ID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
WAITING = {"ready", "blocked"}
ASSIGNED = {"building", "in_review", "approved"}
FINAL = {"done", "canceled"}
ALLOWED = {
    "claim": {"ready"},
    "submit": {"building"},
    "update": {"building"},
    "reject": {"in_review"},
    "approve": {"in_review"},
    "integrate": {"approved"},
    "reassign": ASSIGNED,
    "dependencies": WAITING,
    "cancel": WAITING | ASSIGNED,
}


def _text(value, field):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError(f"Expected nonempty text for {field}")
    try:
        value.encode("utf-8")
    except UnicodeError as exc:
        raise ValueError(f"Invalid Unicode in {field}") from exc
    return value


def _identifier(value, field):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", _text(value, field)):
        raise ValueError(
            f"Use letters, numbers, dots, underscores or hyphens for {field}, starting with a letter or number"
        )


def _validate_pr(url):
    if not re.fullmatch(r"https://[a-zA-Z0-9.-]+/[\w.-]+/[\w.-]+/pull/[1-9][0-9]*", _text(url, "pr")):
        raise ValueError("Supply the HTTPS URL of the implementation PR.")


def _strings(values, field, *, allow_empty=False):
    if not isinstance(values, list) or (not values and not allow_empty):
        raise ValueError(f"Expected a list of strings for {field}")
    for entry in values:
        _text(entry, field)


def _validate_brief(brief):
    if not isinstance(brief, dict) or brief.keys() != BRIEF_FIELDS:
        raise ValueError("Expected a task brief with fields " + ", ".join(sorted(BRIEF_FIELDS)))
    _identifier(brief["id"], "task ID")
    for key in ("title", "goal", "scope"):
        _text(brief[key], key)
    for key in ("checks", "references"):
        _strings(brief[key], key)
    deps = brief["depends_on"]
    _strings(deps, "depends_on", allow_empty=True)
    if len(deps) != len(set(deps)):
        raise ValueError("Task lists a dependency more than once")


def _validate_graph(tasks):
    graph = {}
    for key, task in tasks.items():
        graph[key] = task["depends_on"]
        for dep in graph[key]:
            if dep not in tasks:
                raise ValueError(f"{key} requires unknown task {dep} in this feature")
    try:
        TopologicalSorter(graph).prepare()
    except CycleError as exc:
        raise ValueError("Dependency cycle: " + " -> ".join(exc.args[1])) from exc


def stage(tasks, task):
    if task["stage"] in WAITING:
        return "ready" if all(tasks[dep]["stage"] == "done" for dep in task["depends_on"]) else "blocked"
    return task["stage"]


def _validate_task(key, task):
    if not isinstance(task, dict) or task.keys() != BRIEF_FIELDS | STATE_FIELDS or task["id"] != key:
        raise ValueError(f"Invalid task record for {key}")
    _validate_brief({k: task[k] for k in BRIEF_FIELDS})
    _strings(task["notes"], "notes", allow_empty=True)
    stage = _text(task["stage"], "stage")
    if stage not in WAITING | ASSIGNED | FINAL:
        raise ValueError(f"Unknown stage for {key}")
    owner = task["owner"]
    if stage in WAITING and owner is not None:
        raise ValueError(f"Unclaimed task {key} has an owner")
    if owner is not None or stage in ASSIGNED or stage == "done":
        _text(owner, "owner")
    if stage == "done":
        if not COMMIT_ID.fullmatch(_text(task["commit"], "commit")):
            raise ValueError(f"Invalid commit for {key}")
    elif task["commit"] is not None:
        raise ValueError(f"Unexpected commit for {key}")


def validate_store(features: dict) -> None:
    """Refuse inconsistent local state, even when a filtered view would hide it."""
    if not isinstance(features, dict):
        raise ValueError("Invalid feature store")  # noqa: TRY004 - corrupt file contents
    seen = set()
    for name, feature in features.items():
        _identifier(name, "feature name")
        if not isinstance(feature, dict) or feature.keys() != FEATURE_FIELDS:
            raise ValueError(f"Invalid feature record for {name}")
        _text(feature["branch"], "branch")
        tasks = feature["tasks"]
        if feature["name"] != name or not isinstance(feature["closed"], bool) or not isinstance(tasks, dict):
            raise ValueError(f"Invalid feature data for {name}")
        for key, task in tasks.items():
            if key in seen:
                raise ValueError(f"Duplicate task ID {key}")
            seen.add(key)
            _validate_task(key, task)
        _validate_graph(tasks)
        if feature["pr"] is not None:
            _validate_pr(feature["pr"])
            if not any(t["stage"] == "done" for t in tasks.values()):
                raise ValueError(f"No landed task for linked feature {name}")
            if feature["closed"] and not feature["review_commit"]:
                raise ValueError(f"Missing merged head for {name}")
        head = feature["review_commit"]
        if head is not None and (not feature["pr"] or not COMMIT_ID.fullmatch(_text(head, "review_commit"))):
            raise ValueError(f"Invalid review head for {name}")
        for task in tasks.values():
            if (feature["closed"] or head) and task["stage"] not in FINAL:
                raise ValueError(f"Finished feature {name} contains unfinished work")
            if task["stage"] in ASSIGNED | {"done"} and any(
                tasks[d]["stage"] != "done" for d in task["depends_on"]
            ):
                raise ValueError(f"Task {task['id']} started before its dependencies were done")


def _view(feature, task):
    tasks = feature["tasks"]
    return dict(
        task,
        feature=feature["name"],
        stage=stage(tasks, task),
        dependency_stages={key: stage(tasks, tasks[key]) for key in task["depends_on"]},
    )


class UnknownFeature(ValueError):
    """This feature has no local records."""


def _feature(features, name):
    if name not in features:
        raise UnknownFeature(f"Unknown feature {name}")
    return features[name]


def _awaiting_review(feature):
    if feature["closed"] or not feature["review_commit"]:
        return False
    try:
        return branch_tip(feature["branch"]) == feature["review_commit"]
    except (ValueError, OSError, subprocess.TimeoutExpired):
        # A missing ref must not hide history or work on other branches.
        return False


def dashboard(features, name, include_closed):
    selected = (
        [_feature(features, name)]
        if name is not None
        else [features[k] for k in sorted(features) if include_closed or not features[k]["closed"]]
    )
    rows = []
    for feature in selected:
        tasks = [_view(feature, task) for _, task in sorted(feature["tasks"].items())]
        counts = Counter(task["stage"] for task in tasks)
        rows.append(
            dict(feature, tasks=tasks, counts=dict(counts), awaiting_review=_awaiting_review(feature))
        )
    return {"features": rows}


def _edit_dependencies(tasks, task, args):
    deps = task["depends_on"].copy()
    old = args.remove if args.remove is not None else args.replace[0]
    if old not in deps:
        raise ValueError(f"{task['id']} does not depend on {old}")
    if args.remove is not None:
        deps.remove(old)
    else:
        new = args.replace[1]
        if new in deps:
            raise ValueError(f"{task['id']} already depends on {new}")
        deps[deps.index(old)] = new
    candidate = dict(task, depends_on=deps)
    _validate_graph(tasks | {task["id"]: candidate})
    task["depends_on"] = deps


def _transition(feature, task, args):
    action = args.action
    current = stage(feature["tasks"], task)
    if current not in ALLOWED[action]:
        raise ValueError(f"Cannot {action} task {args.id} while {current}")
    match action:
        case "claim":
            task.update(owner=_text(args.owner, "owner"), stage="building")
        case "update":
            if task["owner"] != args.owner:
                raise ValueError("Only the current owner can update a task")
            _text(args.message, "message")
        case "submit":
            task["stage"] = "in_review"
        case "approve" | "reject":
            reviewer = _text(args.reviewer, "reviewer")
            if action == "approve":
                task["notes"].append(f"{reviewer} approved")
                task["stage"] = "approved"
            else:
                task["notes"].append(f"{reviewer} requested changes: {_text(args.reason, 'reason')}")
                task["stage"] = "building"
        case "integrate":
            task.update(commit=integrated_commit(feature["branch"], args.commit), stage="done")
        case "reassign":
            owner = _text(args.owner, "owner")
            reason = _text(args.reason, "reason")
            task["notes"].append(f"Reassigned from {task['owner']} to {owner}: {reason}")
            task.update(owner=owner, stage="building")
        case "cancel":
            task["notes"].append(f"Canceled: {_text(args.reason, 'reason')}")
            task["stage"] = "canceled"
        case "dependencies":
            _edit_dependencies(feature["tasks"], task, args)


def _review(feature, args):
    _validate_pr(args.pr)
    if feature["pr"] and args.pr != feature["pr"]:
        raise ValueError(f"Feature {args.name} already links to {feature['pr']}")
    landed = {task["commit"] for task in feature["tasks"].values() if task["stage"] == "done"}
    if not landed:
        raise ValueError("No task has landed yet.")
    branch = feature["branch"]
    head = resolve_commit(args.commit)
    for commit in landed:
        require_ancestor(commit, head, branch)
    if head != branch_tip(branch):
        raise ValueError(f"Review requires the current tip of {branch}")
    feature.update(pr=args.pr, review_commit=head)
    return {"message": f"Awaiting review of {head} at {args.pr}"}


def _feature_command(features, args):
    if args.action == "create":
        _identifier(args.name, "feature name")
        if args.name in features:
            raise ValueError(f"Feature {args.name} already exists")
        require_branch(args.branch)
        features[args.name] = {
            "name": args.name,
            "branch": args.branch,
            "closed": False,
            "pr": None,
            "review_commit": None,
            "tasks": {},
        }
        return {"message": f"Created feature {args.name}"}

    feature = _feature(features, args.name)
    branch = feature["branch"]
    if args.action == "reopen":
        if not feature["closed"]:
            raise ValueError(f"Feature {args.name} is already open")
        if feature["pr"]:
            raise ValueError(f"Cannot reopen a merged feature: {feature['pr']}")
        require_branch(branch)
        feature["closed"] = False
        return {"message": f"Reopened feature {args.name} on {branch}"}

    if feature["closed"]:
        raise ValueError(f"Feature {args.name} is closed")
    if args.action == "decision":
        _text(args.id, "decision ID")
        if not args.resolve:
            _text(args.request, "request")
            if args.answer is not None:
                raise ValueError("Use --answer only with --resolve")
        elif args.answer is not None:
            _text(args.answer, "answer")
        verb = "Resolved" if args.resolve else "Requested"
        return {"message": f"{verb} a decision for {args.name}"}
    tasks = feature["tasks"].values()
    if any(task["stage"] not in FINAL for task in tasks):
        raise ValueError(f"Feature {args.name} has unfinished tasks")
    if args.action == "review":
        return _review(feature, args)

    if args.merged_pr != feature["pr"]:
        if not feature["pr"]:
            raise ValueError(f"Feature {args.name} has no linked PR")
        raise ValueError(f"Confirm the merge with --merged-pr {feature['pr']}")
    if feature["pr"] and not _awaiting_review(feature):
        raise ValueError(f"No current review handoff for {branch}")
    feature["closed"] = True
    return {"message": f"Closed feature {args.name}"}


def execute(features: dict, args: Namespace) -> dict:
    """Validate the command before changing any records."""
    if args.group == "tasks":
        return dashboard(features, args.feature, getattr(args, "include_closed", False))
    if args.group == "feature":
        return _feature_command(features, args)
    if args.action == "create":
        feature = _feature(features, args.feature)
    else:
        feature = next((f for f in features.values() if args.id in f["tasks"]), None)
        if feature is None:
            raise ValueError(f"Unknown task {args.id}")
        if args.action == "show":
            return _view(feature, feature["tasks"][args.id])

    if feature["closed"]:
        raise ValueError(f"Feature {feature['name']} is closed")
    tasks = feature["tasks"]
    if args.action == "create":
        _validate_brief(args.brief)
        key = args.brief["id"]
        if any(key in f["tasks"] for f in features.values()):
            raise ValueError(f"Task {key} already exists")
        task = dict(args.brief, stage="ready", notes=[], owner=None, commit=None)
        _validate_graph(tasks | {key: task})
        tasks[key] = task
        # Even a canceled follow-up needs a new report and handoff at the same tip.
        feature["review_commit"] = None
    else:
        task = tasks[args.id]
        _transition(feature, task, args)
    for item in tasks.values():
        item["stage"] = stage(tasks, item)
    return {"message": f"{task['id']} {task['stage'].replace('_', ' ')}"}
