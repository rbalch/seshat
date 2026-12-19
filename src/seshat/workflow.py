"""Task transitions and views. The caller holds the store lock through the write."""

import re
from argparse import Namespace
from collections import Counter
from graphlib import CycleError, TopologicalSorter

from .repository import integrated_commit, require_branch

BRIEF_FIELDS = {"id", "title", "goal", "scope", "checks", "references", "depends_on"}
STATE_FIELDS = {"stage", "owner", "notes", "commit"}
WAITING = {"ready", "blocked"}
ASSIGNED = {"building", "in_review", "approved"}
FINAL = {"done", "canceled"}
ALLOWED = {
    "claim": {"ready"},
    "submit": {"building"},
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


def _stage(tasks, task):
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
        if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", _text(task["commit"], "commit")):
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
        if not isinstance(feature, dict) or feature.keys() != {"name", "branch", "closed", "tasks"}:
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
        for task in tasks.values():
            if feature["closed"] and task["stage"] not in FINAL:
                raise ValueError(f"Closed feature {name} contains unfinished work")
            if task["stage"] in ASSIGNED | {"done"} and any(
                tasks[d]["stage"] != "done" for d in task["depends_on"]
            ):
                raise ValueError(f"Task {task['id']} started before its dependencies were done")


def _view(feature, task):
    tasks = feature["tasks"]
    return dict(
        task,
        feature=feature["name"],
        stage=_stage(tasks, task),
        dependency_stages={key: _stage(tasks, tasks[key]) for key in task["depends_on"]},
    )


class UnknownFeature(ValueError):
    """This feature has no local records."""


def _feature(features, name):
    if name not in features:
        raise UnknownFeature(f"Unknown feature {name}")
    return features[name]


def _dashboard(features, name):
    selected = (
        [_feature(features, name)]
        if name is not None
        else [features[k] for k in sorted(features) if not features[k]["closed"]]
    )
    rows = []
    for feature in selected:
        tasks = [_view(feature, task) for _, task in sorted(feature["tasks"].items())]
        counts = Counter(task["stage"] for task in tasks)
        rows.append(dict(feature, tasks=tasks, counts=dict(counts)))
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
    current = _stage(feature["tasks"], task)
    if current not in ALLOWED[action]:
        raise ValueError(f"Cannot {action} task {args.id} while {current}")
    match action:
        case "claim":
            task.update(owner=_text(args.owner, "owner"), stage="building")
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


def execute(features: dict, args: Namespace) -> dict:
    """Validate the command before changing any records."""
    if args.group == "tasks":
        return _dashboard(features, args.feature)
    if args.group == "feature" and args.action == "create":
        _identifier(args.name, "feature name")
        if args.name in features:
            raise ValueError(f"Feature {args.name} already exists")
        require_branch(args.branch)
        features[args.name] = {"name": args.name, "branch": args.branch, "closed": False, "tasks": {}}
        return {"message": f"Created feature {args.name}"}

    if args.group == "feature":
        feature = _feature(features, args.name)
    elif args.action == "create":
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
    if args.group == "feature":
        if any(task["stage"] not in FINAL for task in tasks.values()):
            raise ValueError(f"Feature {args.name} has unfinished tasks")
        feature["closed"] = True
        return {"message": f"Closed feature {args.name}"}
    if args.action == "create":
        _validate_brief(args.brief)
        key = args.brief["id"]
        if any(key in f["tasks"] for f in features.values()):
            raise ValueError(f"Task {key} already exists")
        task = dict(args.brief, stage="ready", notes=[], owner=None, commit=None)
        _validate_graph(tasks | {key: task})
        tasks[key] = task
    else:
        task = tasks[args.id]
        _transition(feature, task, args)
    for item in tasks.values():
        item["stage"] = _stage(tasks, item)
    return {"message": f"{task['id']} {task['stage'].replace('_', ' ')}"}
