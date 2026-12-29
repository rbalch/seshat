"""Rich snapshots of the same records the CLI returns as JSON."""

import re
from datetime import UTC, datetime

from rich.console import Console
from rich.table import Table
from rich.text import Text

GOLD = "#ffc86b"
AQUA = "#54e6da"
MUTED = "#9bb0bc"
CORAL = "#ff9282"
STAGES = {
    "done": ("✓", "#84d6ac"),
    "approved": ("◇", AQUA),
    "in_review": ("◎", GOLD),
    "building": ("◈", AQUA),
    "ready": ("○", "#a9bcff"),
    "blocked": ("×", CORAL),
    "canceled": ("–", MUTED),
}


# Strip CSI and OSC sequences, including links. Leave their visible text alone.
_ESCAPES = re.compile(r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]|(?:\x1b\]|\x9d).*?(?:\x07|\x1b\\|\x9c)")


def _text(value: str, color: str = "") -> Text:
    # Never parse markup or terminal escapes from a task brief.
    return Text(re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", _ESCAPES.sub("", value)), style=color)


def _stage(stage: str) -> Text:
    icon, color = STAGES[stage]
    return Text(f"{icon} {stage.replace('_', ' ')}", style=color)


def _waiting(task: dict) -> Text:
    if task["stage"] == "approved":
        return Text("awaiting integration", style=MUTED)
    if task["stage"] != "blocked":
        return Text()
    blockers = []
    for dep, stage in task["dependency_stages"].items():
        if stage != "done":
            label = f"{dep} (canceled)" if stage == "canceled" else f"needs {dep}"
            blockers.append(_text(label, CORAL))
    return Text("\n").join(blockers)


def _rows(tasks: list[dict], console: Console) -> None:
    compact = console.width < 76
    grid = Table.grid(expand=True, padding=(0, 2))
    if not compact:
        grid.add_column(max_width=12)
        grid.add_column(ratio=1)
        grid.add_column(max_width=12)
        grid.add_column(width=11)
        grid.add_column(max_width=20)
        grid.add_row(*(Text(name, style=MUTED) for name in ("ID", "TASK", "OWNER", "STAGE", "DETAIL")))
    for task in tasks:
        key = _text(task["id"], GOLD)
        title = _text(task["title"])
        owner = _text(task["owner"] or "—", MUTED)
        status = _stage(task["stage"])
        waiting = _waiting(task)
        if compact:
            console.print(key, status, owner, sep="  ")
            console.print(" ", title)
            if waiting:
                console.print(" ", waiting)
        else:
            grid.add_row(key, title, owner, status, waiting)
    if not compact:
        console.print(grid)


def dashboard(data: dict, console: Console) -> None:
    console.print(Text("◆  S E S H A T", style=GOLD), Text("  /  Tasks", style=MUTED))
    if "error" in data:
        console.print(_text(data["error"], CORAL))
    if not data["features"] and not data.get("discovery"):
        console.print("No open features.")
    for feature in data["features"]:
        tasks = feature["tasks"]
        counts = feature["counts"]
        heading = _text(feature["name"], AQUA)
        if feature["closed"]:
            heading.append("  closed", MUTED)
        elif feature.get("awaiting_review"):
            heading.append("  awaiting review", GOLD)
        if pr := feature.get("pr"):
            heading.append(_text("  PR #" + pr.rsplit("/", 1)[-1], AQUA))
        heading.append("   ").append(_text(feature["branch"], MUTED))
        console.print()
        console.print(heading)
        if not tasks:
            console.print("No tasks yet.")
            continue
        summary = Text("  ·  ", style=MUTED).join(
            Text(f"{counts[stage]} {stage.replace('_', ' ')}", style=color)
            for stage, (_, color) in STAGES.items()
            if counts.get(stage)
        )
        console.print(summary)
        console.print(Text("─" * min(console.width, 112), style=MUTED))
        _rows(tasks, console)

    _discovery(data, console)


def _discovery(data, console):
    for status, label, color in (
        ("conflict", "Conflict · Base result with unfinished tasks", CORAL),
        ("invalid", "Invalid specs", CORAL),
        ("check_existing", "Check existing work", GOLD),
        ("ready", "Ready to implement", AQUA),
        ("complete", "Complete", MUTED),
    ):
        rows = [row for row in data.get("discovery", []) if row["status"] == status]
        if rows:
            console.print()
            console.print(_text(label, color))
            for row in rows:
                console.print(_text("  " + row["name"]))
                if reason := row.get("reason"):
                    console.print(_text("    " + reason, MUTED))


def _age(at, now):
    seconds = max(0, int((now - datetime.fromisoformat(at)).total_seconds()))
    for unit, size in (("day", 86400), ("hr", 3600), ("min", 60), ("sec", 1)):
        if seconds >= size or size == 1:
            count = seconds // size
            return f"{count} {unit}" + ("s" if unit == "day" and count != 1 else "")


def _time(at, now):
    stamp = datetime.fromisoformat(at)
    return stamp.strftime("%H:%M" if stamp.date() == now.date() else "%Y-%m-%d %H:%M")


def _activity(event):
    key = event.get("id")
    owner = event.get("owner")
    match event["action"]:
        case "create":
            return f"Created {key}"
        case "claim":
            return f"{owner} claimed {key}"
        case "update":
            return f"{owner} updated {key}. {event['message']}"
        case "submit":
            return f"{owner} submitted {key} for review"
        case "reject":
            return f"{event['reviewer']} requested changes to {key}. {event['reason']}"
        case "approve":
            return f"{event['reviewer']} approved {key}"
        case "integrate":
            return f"{key} landed at {event['commit'][:8]}"
        case "reassign":
            return f"Reassigned {key} to {owner}. {event['reason']}"
        case "cancel":
            return f"Canceled {key}. {event['reason']}"
        case "dependencies":
            return f"{key} now needs " + (", ".join(event["depends_on"]) or "no other tasks")
        case "decision":
            if event["resolved"]:
                return f"Resolved {key}" + (f". {event['answer']}" if event.get("answer") else "")
            return f"Requested {key}. {event['request']}"
        case "review":
            return f"Requested review of {event['pr']}"
        case "verify" | "diff" | "report":
            label = "Check runner failed" if "error" in event else "Checks ran"
            return f"{label} on {event['revision'][:8]}"
        case _:
            return event["action"]


def _checks(run, now, console):
    if run is None:
        console.print(_text("No checks recorded.", MUTED))
        return
    line = f"Checks at {run['revision'][:8]}  {_time(run['at'], now)} UTC"
    console.print(_text(line + ("  stale" if run["stale"] else ""), GOLD if run["stale"] else AQUA))
    if "error" in run:
        console.print(_text("  " + run["error"], CORAL))
        return
    console.print(_text("  ".join(f"{run['counts'][s]} {s}" for s in ("passed", "failed", "blocked"))))
    for key in run["unmet"]:
        status = run["outcomes"][key]
        console.print(_text(f"  {status.capitalize()}  {key}", CORAL if status == "failed" else GOLD))


def progress(data: dict, console: Console) -> None:
    now = datetime.now(UTC)
    selected = data["filter"]["feature"]
    if selected is not None:
        hidden = data["filter"]["hidden"]
        noun = "feature" if hidden == 1 else "features"
        console.print(_text(f"{selected}    {hidden} other {noun} hidden", AQUA))
    if "error" in data:
        console.print(_text(data["error"], CORAL))
    if not data["features"] and not data.get("discovery"):
        console.print("No open features.")
    for item in data["attention"]:
        reason = f"Review {item['pr']}" if item["kind"] == "pr" else f"{item['id']}  {item['request']}"
        prefix = "" if selected is not None else item["feature"] + "  "
        console.print(_text(f"Needs you  {prefix}{reason}", GOLD))
    for feature in data["features"]:
        heading = feature["name"]
        if pr := feature.get("pr"):
            heading += "  PR #" + pr.rsplit("/", 1)[-1]
        console.print()
        if selected is None or feature.get("pr"):
            console.print(_text(heading, AQUA))
        if not feature["tasks"]:
            console.print("No tasks yet.")
        for task in feature["tasks"]:
            status = task["stage"].replace("_", " ").capitalize()
            since = task["stage_since"]
            status += " for " + _age(since, now) if since else " (start unknown)"
            console.print(_text(task["id"], GOLD), _text(task["title"]), sep="  ")
            console.print(_text(f"  {task['owner'] or 'Unassigned'}  {status}"))
            if waiting := _waiting(task):
                for blocker in waiting.split():
                    console.print(" ", blocker)
            if update := task["update"]:
                label = "Last update" if task["stage"] in {"done", "canceled"} else "Updated"
                note = f"{label} {_age(update['at'], now)} ago. {update['message']}"
                for line in _text(note, MUTED).wrap(console, max(1, console.width - 2)):
                    console.print(" ", line)
        console.print()
        _checks(feature["verification"], now, console)
    _discovery(data, console)
    if data["events"]:
        console.print()
        console.print(_text("Recent activity (UTC)", AQUA))
        for event in data["events"]:
            prefix = "" if selected is not None else event["feature"] + "  "
            console.print(_text(f"{_time(event['at'], now)}  {prefix}{_activity(event)}"))


def detail(task: dict, console: Console) -> None:
    console.print(_text(task["id"], GOLD), _text(task["title"]), sep="  ")
    console.print(
        _text(task["feature"], AQUA), _stage(task["stage"]), _text(task["owner"] or "unassigned"), sep="  "
    )
    if task["commit"]:
        console.print(_text(task["commit"], MUTED))
    console.print()
    for label, field in [
        ("Goal", "goal"),
        ("Scope", "scope"),
        ("Checks", "checks"),
        ("References", "references"),
    ]:
        console.print(Text(label, style=GOLD))
        value = task[field]
        for line in value if isinstance(value, list) else [value]:
            console.print(" ", _text(line))
    console.print(Text("Dependencies", style=GOLD))
    if not task["dependency_stages"]:
        console.print("  None")
    for dep, status in task["dependency_stages"].items():
        console.print(" ", _text(dep), _stage(status))
    if task["notes"]:
        console.print(Text("Review and handoff notes", style=GOLD))
        for note in task["notes"]:
            console.print(" ", _text(note))


def verification(report: dict, action: str, console: Console) -> None:
    counts = report["counts"]
    before = report.get("before", {})
    palette = {"passed": "#84d6ac", "failed": CORAL, "blocked": GOLD}
    console.print(_text("◆  S E S H A T", GOLD), _text(f" /  {report['feature']} · {action}", AQUA))
    revision = report["revision"][:8]
    if before:
        revision = f"{report['starting_revision'][:8]} → {revision}"
    label = "uncommitted changes" if report["dirty"] else "clean working tree"
    console.print(_text(f"{revision} · {label}", GOLD if report["dirty"] else MUTED))
    console.print(
        Text("  ·  ", style=MUTED).join(_text(f"{counts[s]} {s}", color) for s, color in palette.items())
    )
    console.print(Text("─" * min(console.width, 92), style=MUTED))
    for key, outcome in report["scenarios"].items():
        line = _text(key)
        if before:
            line.append(f"   {before[key]} →", MUTED)
        line.append(f"  {outcome}", palette[outcome])
        if key in report.get("regressed", []):
            line.append("   regression", CORAL)
        elif key in report.get("improved", []):
            line.append("   fixed", AQUA)
        console.print(line)
        if reason := report["evidence"].get(key):
            console.print(_text("  " + reason.splitlines()[-1], MUTED))
    if action == "baseline":
        console.print(_text(f"Saved features/{report['feature']}/baseline.json", AQUA))


def handoff(data: dict, console: Console) -> None:
    if "actions" not in data:
        console.print(
            _text(data["feature"], GOLD),
            _text(data["branch"], AQUA),
            "started" if data["created"] else "registered",
        )
        return
    console.print(_text("◆  S E S H A T", GOLD), _text(" /  Next", MUTED))
    if "error" in data:
        console.print(_text(data["error"], CORAL))
    if not data["actions"]:
        console.print("No next actions.")
    for row in data["actions"]:
        label = row["action"]
        line = _text(f"{label:<14} ", CORAL if label in {"blocked", "replan"} else AQUA)
        line.append(_text(row["feature"] + "  ", GOLD))
        line.append(_text(row["branch"], MUTED))
        if "pr" in row:
            line.append(_text("  " + row["pr"], AQUA))
        if "rule" in row:
            line.append(_text(f"  {row['rule']}  count {row['count']}", GOLD))
        if "id" in row:
            line.append(_text("  " + row["id"], GOLD))
            line.append(_text("  " + row["title"]))
            if row["owner"]:
                line.append(_text("  " + row["owner"], MUTED))
            if row["waiting_on"]:
                line.append(
                    _text("  needs " + ", ".join(f"{k} ({v})" for k, v in row["waiting_on"].items()), CORAL)
                )
        console.print(line)


def _finding(row, console):
    console.print(_text(f"{row['id']}  {row['feature']}  {row['kind']}  {row['occurrence']}", GOLD))
    for field in ("source", "evidence", "correction", "dismissed"):
        if field in row:
            console.print(_text(f"  {field}: {row[field]}"))


def ledger_view(data: dict, console: Console) -> None:
    if "passed" in data:
        label = "passed" if data["passed"] else data["error"]
        console.print(_text(f"{data['rule']}  {label}", AQUA if data["passed"] else CORAL))
        for test, status in data.get("examples", {}).items():
            console.print(_text(f"  {test}  {status}"))
    elif "rules" in data:
        if not data["rules"]:
            console.print("No findings.")
        for rule, group in data["rules"].items():
            console.print(
                _text(f"{rule}  count {group['count']}  false alarms {group['false_alarms']}", AQUA)
            )
            for row in group["findings"]:
                _finding(row, console)
    else:
        console.print(_text(data["rule"], AQUA))
        _finding(data, console)


def tool_view(data: dict, console: Console) -> None:
    if "activities" in data:
        if not data["activities"]:
            console.print("No observations.")
        for name, group in data["activities"].items():
            console.print(_text(f"{name}  {group['status']}  {group['count']}", AQUA))
            for row in group["observations"]:
                console.print(_text(f"  {row['feature']}  {row['variation']}  {row['id']}"))
                console.print(_text(f"    {row['evidence']}", MUTED))
            for row in group["dismissals"]:
                console.print(_text(f"  Dismissed {row['target']}  {row['reason']}", MUTED))
    elif "target" in data:
        console.print(_text(f"Dismissed {data['target']}  {data['reason']}  {data['id']}"))
    elif "activity" in data:
        console.print(_text(f"Saved {data['activity']}  {data['feature']}  {data['id']}"))
    else:
        if data.get("tools") == []:
            console.print("No project tools.")
        for tool in data.get("tools", [data]):
            console.print(_text(tool["name"], AQUA), _text(tool["description"]))
            console.print(_text(f"  {tool['when']}", MUTED))
        if "runs" in data:
            import json

            console.print(_text("  " + json.dumps(data["command"], ensure_ascii=False)))
            console.print(_text(f"  {data['runs']['passed']} passed  {data['runs']['failed']} failed"))
