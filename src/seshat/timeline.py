"""Timeline choices and labels from one read-only progress view."""

from dataclasses import dataclass

from .discovery import completion_order
from .display import _activity, _age, _text, _time, _waiting
from .workflow import ASSIGNED, FINAL


@dataclass
class Item:
    name: str
    status: str
    feature: dict | None = None
    task: dict | None = None
    reason: str = ""
    activity: str = ""

    @property
    def key(self):
        if self.task:
            return ("task", self.task["id"])
        return ("feature" if self.feature else "discovery", self.name)

    @property
    def at(self):
        if not self.task:
            return None
        update = self.task["update"]
        return max(self.activity, self.task["stage_since"] or "", update["at"] if update else "") or None

    @property
    def title(self):
        if self.task:
            return f"{self.task['id']}  {self.task['title']}"
        return self.name

    @property
    def active(self):
        return self.task is not None and self.task["stage"] in ASSIGNED

    def lines(self, now):
        if not self.task:
            return [self.status, self.title, self.reason] if self.reason else [self.status, self.title]
        task = self.task
        since = task["stage_since"]
        age = _age(since, now) if since else "start unknown"
        owner = task["owner"] or "Unassigned"
        lines = [f"{self.status}  ·  {owner}  ·  {age}", self.title]
        if waiting := _waiting(task):
            lines.append(waiting.plain.replace("\n", ", "))
        if update := task["update"]:
            lines.append(f"{update['message']}  ·  {_age(update['at'], now)} ago")
        return lines


def _pr(feature):
    return "  PR #" + feature["pr"].rsplit("/", 1)[-1] if feature.get("pr") else ""


def _completion(feature):
    return "Merged" if feature and feature["closed"] and feature["pr"] else "Completed"


def _last(data, local, names, ranks):
    name = data["filter"]["feature"]
    if name is not None:
        tasks = local[name]["tasks"] if name in local else []
        done = [task for task in tasks if task["stage"] == "done"]
        if done:
            task = max(done, key=lambda t: t["stage_since"] or "")
            label = "Last" if task["stage_since"] else "Completed"
            return label, f"Integrated  {task['id']}  {task['title']}"
        if name in names:
            return "Completed", name + _pr(local.get(name, {}))
        return "Last", "No completion recorded"
    if not names:
        return "Last", "No completion recorded"
    if all(name in ranks for name in names) and (len(names) == 1 or ranks[names[0]] != ranks[names[1]]):
        feature = local.get(names[0], {})
        return "Last", _completion(feature) + "  " + names[0] + _pr(feature)
    return "Completed", ", ".join(names)


def _task_item(feature, task, activity=""):
    stage = task["stage"].replace("_", " ").capitalize()
    return Item(feature["name"], stage, feature, task, activity=activity)


def timeline(data, history):
    local = {f["name"]: f for f in data["features"] + data["history"]}
    ranks = completion_order(data["base"]) if data["completed"] else {}
    names = set(data["completed"]) | {f["name"] for f in data["history"]}
    names = sorted(names, key=lambda name: (ranks.get(name, float("inf")), name))
    last = _last(data, local, names, ranks)
    # Reassignment and dependency edits can leave the stage start unchanged.
    activity = {}
    for event in data["events"]:
        if "id" in event and event["action"] != "decision":
            activity.setdefault(event["id"], event["at"])
    items = []
    for feature in data["features"]:
        tasks = [_task_item(feature, t, activity.get(t["id"], "")) for t in feature["tasks"]]
        if feature["awaiting_review"]:
            items.append(Item(feature["name"], "Needs you" + _pr(feature), feature))
        elif not tasks:
            items.append(Item(feature["name"], "No tasks yet" + _pr(feature), feature))
        items.extend(sorted(tasks, key=lambda i: (i.task["stage"] not in FINAL, not i.active, i.at or "")))
    labels = {
        "ready": "Ready to implement",
        "check_existing": "Check existing work",
        "conflict": "Conflict · Base result with unfinished tasks",
        "invalid": "Invalid spec",
    }
    for row in data.get("discovery", []):
        items.append(Item(row["name"], labels[row["status"]], reason=row.get("reason", "")))
    if not history and items:
        return last, items
    for name in names if history else names[:1]:
        feature = local.get(name)
        if feature and feature not in data["history"]:
            continue
        label = _completion(feature)
        items.append(Item(name, label + _pr(feature or {}), feature))
        if feature and (history or data["filter"]["feature"]):
            done = sorted(feature["tasks"], key=lambda t: t["stage_since"] or "", reverse=True)
            if not history:
                done = [t for t in done if t["stage"] == "done"][:1]
            items.extend(_task_item(feature, task) for task in done)
    return last, items


def summary(data, items, selected):
    active = [item for item in items if item.active]
    update = None
    if active:
        current = selected if selected in active else max(active, key=lambda item: item.at or "")
        if current is not selected:
            update = current.task["update"]
        others = f" +{len(active) - 1} active" if len(active) > 1 else ""
        now = f"{current.task['id']} · {current.status} · {current.task['owner']}{others}  {current.task['title']}"
    elif not data["features"]:
        now = "No open work"
    else:
        now = "No active tasks"
        for feature in data["features"]:
            if feature["awaiting_review"]:
                now = feature["name"] + _pr(feature) + " awaiting review"
                break
    choices = [i for i in items if i.status in ("Ready", "Ready to implement")]
    ready = [i.key[1] if len(choices) > 1 else i.title for i in choices]
    yield "Now", now
    if update:
        yield "Latest update", update["message"]
    yield "Ready to start", "   /   ".join(ready) or "None"


def counts(feature, width=58):
    tasks = feature["tasks"]
    total = f" of {len(tasks)}" if tasks else ""
    done = f"Tasks done  {feature['counts'].get('done', 0)}{total}"
    run = feature["verification"]
    if not run:
        return done, "No checks recorded"
    if "error" in run:
        checks = "Check run failed"
    else:
        counts = run["counts"]
        checks = f"Checks passed {counts['passed']} of {sum(counts.values())}"
        gaps = [f"{counts[s]} {s}" for s in ("failed", "blocked") if counts[s]]
        if gaps:
            separator = "  " if len(checks + "  " + "  ".join(gaps)) <= width else "\n"
            checks += separator + "  ".join(gaps)
    return done, checks + ("  stale" if run["stale"] else "")


def attention(data):
    for row in sorted(data["attention"], key=lambda row: row["kind"] == "pr"):
        reason = row.get("request") or "Review PR #" + row["pr"].rsplit("/", 1)[-1]
        yield f"{row['feature']}  ·  {reason}"


def events(data, now):
    for row in data["events"]:
        yield _text(f"{_time(row['at'], now)}  {row['feature']}  {_activity(row)}")
