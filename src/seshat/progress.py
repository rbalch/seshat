"""Clone-local history and the current facts that outlive the recent activity list."""

import json
import subprocess
from datetime import UTC, datetime, timedelta

from .repository import branch_tip
from .workflow import COMMIT_ID, _strings, _text


def _installed(db):
    if db is None:
        return False
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version not in (0, 1):
        raise ValueError("Unsupported progress database version")
    return version == 1


def _install(db):
    # Use individual statements so the caller can roll back the whole command, including DDL.
    if _installed(db):
        return
    db.execute("""CREATE TABLE events(
        seq INTEGER PRIMARY KEY, feature TEXT NOT NULL REFERENCES features(name),
        action TEXT NOT NULL, at TEXT NOT NULL, details TEXT NOT NULL)""")
    db.execute("CREATE INDEX by_feature ON events(feature, seq)")
    db.execute("""CREATE TABLE task_progress(
        id TEXT PRIMARY KEY REFERENCES tasks(id), stage_since TEXT, message TEXT, updated TEXT)""")
    db.execute("""CREATE TABLE decisions(
        feature TEXT REFERENCES features(name), id TEXT, request TEXT NOT NULL, PRIMARY KEY(feature, id))""")
    db.execute("PRAGMA user_version=1")


def event(db, feature, action, **details):
    _install(db)
    at = datetime.now(UTC).isoformat()
    db.execute(
        "INSERT INTO events(feature, action, at, details) VALUES (?, ?, ?, ?)",
        (feature, action, at, json.dumps(details)),
    )
    return at


def record_task(db, feature, key, before, args):
    tasks = feature["tasks"]
    task = tasks[key]
    details = {"id": key, "owner": task["owner"]}
    for field in ("reviewer", "reason", "message"):
        if hasattr(args, field):
            details[field] = getattr(args, field)
    if args.action == "integrate":
        details["commit"] = task["commit"]
    if args.action in {"create", "dependencies"}:
        details["depends_on"] = task["depends_on"]
    at = event(db, feature["name"], args.action, **details)
    for name, item in tasks.items():
        if before.get(name) != item["stage"]:
            db.execute(
                """INSERT INTO task_progress(id, stage_since) VALUES (?, ?)
                ON CONFLICT(id) DO UPDATE SET stage_since=excluded.stage_since""",
                (name, at),
            )
    if args.action == "update":
        db.execute(
            """INSERT INTO task_progress(id, message, updated) VALUES (?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET message=excluded.message, updated=excluded.updated""",
            (key, args.message, at),
        )
    elif args.action == "reassign":
        db.execute("UPDATE task_progress SET message=NULL, updated=NULL WHERE id=?", (key,))


def decision(db, args):
    _install(db)
    key = (args.name, args.id)
    row = db.execute("SELECT request FROM decisions WHERE feature=? AND id=?", key).fetchone()
    if args.resolve:
        if row is None:
            raise ValueError(f"No matching open decision for {args.name}")
        db.execute("DELETE FROM decisions WHERE feature=? AND id=?", key)
        request = row[0]
    else:
        if row:
            raise ValueError(f"This decision is already open for {args.name}")
        request = args.request
        db.execute("INSERT INTO decisions VALUES (?, ?, ?)", (*key, request))
    event(db, args.name, "decision", id=args.id, request=request, resolved=args.resolve, answer=args.answer)


def _timestamp(value):
    if not isinstance(value, str) or datetime.fromisoformat(value).utcoffset() != timedelta(0):
        raise ValueError("Invalid UTC timestamp in progress history")
    return value


def _check_run(row):
    if not COMMIT_ID.fullmatch(_text(row.get("revision"), "revision")) or type(row.get("dirty")) is not bool:
        raise ValueError("Invalid revision or edit status in check history")
    if "error" in row:
        _text(row["error"], "check error")
        return
    counts, outcomes = row.get("counts"), row.get("outcomes")
    _strings(row.get("unmet"), "unmet checks", allow_empty=True)
    if (
        not isinstance(counts, dict)
        or counts.keys() != {"passed", "failed", "blocked"}
        or any(type(v) is not int or v < 0 for v in counts.values())
        or not isinstance(outcomes, dict)
        or set(row["unmet"]) != outcomes.keys()
        or any(v not in ("failed", "blocked") for v in outcomes.values())
    ):
        raise ValueError("Invalid acceptance results in progress history")


# Check fields before either view starts printing. SQLite stores the event details as JSON.
_FIELDS = {
    "create": ("id",),
    "claim": ("id", "owner"),
    "update": ("id", "owner", "message"),
    "submit": ("id", "owner"),
    "approve": ("id", "reviewer"),
    "reject": ("id", "reviewer", "reason"),
    "integrate": ("id", "commit"),
    "reassign": ("id", "owner", "reason"),
    "cancel": ("id", "reason"),
    "dependencies": ("id",),
    "decision": ("id", "request"),
    "review": ("pr", "commit"),
}


def _details(action, raw):
    row = json.loads(raw)
    if not isinstance(row, dict) or not row:
        raise ValueError("Invalid event in progress history")
    if action in ("verify", "diff", "report"):
        _check_run(row)
        return row
    if action not in _FIELDS:
        raise ValueError("Unknown event in progress history")
    for field in _FIELDS[action]:
        _text(row.get(field), field)
    if action in ("create", "dependencies"):
        _strings(row.get("depends_on"), "dependencies", allow_empty=True)
    if action == "decision":
        if type(row.get("resolved")) is not bool:
            raise ValueError("Missing decision status in progress history")
        if row.get("answer") is not None:
            _text(row["answer"], "answer")
    return row


def _verification(db, feature):
    row = db.execute(
        """SELECT action, at, details FROM events WHERE feature=? AND action IN ('verify','diff','report')
        ORDER BY seq DESC LIMIT 1""",
        (feature["name"],),
    ).fetchone()
    if not row:
        return None
    action, at, details = row
    result = _details(action, details)
    try:
        tip = branch_tip(feature["branch"])
    except (ValueError, OSError, subprocess.TimeoutExpired):
        tip = None
    result.update(at=_timestamp(at), stale=result.pop("dirty") or tip != result["revision"])
    return result


def snapshot(db, data, name):
    visible = {row["name"] for section in ("features", "discovery") for row in data.get(section, [])}
    if name is not None:
        for section in ("features", "discovery"):
            data[section] = [row for row in data.get(section, []) if row["name"] == name]
    hidden = len(visible - {name}) if name is not None else 0
    attention = []
    events = []
    data.update(filter={"feature": name, "hidden": hidden}, attention=attention, events=events)
    installed = enrich(db, data["features"], attention)
    names = [f["name"] for f in data["features"]]
    if installed and names:
        marks = ",".join("?" for _ in names)
        for key, action, at, details in db.execute(
            f"SELECT feature, action, at, details FROM events WHERE feature IN ({marks}) ORDER BY seq DESC LIMIT 50",
            names,
        ):
            events.append(dict(_details(action, details), feature=key, action=action, at=_timestamp(at)))
    return data


def review_sequence(db, name):
    # A new handoff can repeat both the URL and the head. Older stores lack events.
    if _installed(db):
        return db.execute(
            "SELECT max(seq) FROM events WHERE feature=? AND action='review'", (name,)
        ).fetchone()[0]
    return None


def enrich(db, features, attention=None):
    installed = _installed(db)
    for feature in features:
        key = feature["name"]
        if attention is not None and feature["awaiting_review"]:
            attention.append({"feature": key, "kind": "pr", "pr": feature["pr"]})
        feature["verification"] = _verification(db, feature) if installed else None
        tasks = {task["id"]: task for task in feature["tasks"]}
        for task in tasks.values():
            task.update(stage_since=None, update=None)
        if not installed:
            continue
        if attention is not None:
            for decision_id, request in db.execute(
                "SELECT id, request FROM decisions WHERE feature=? ORDER BY id", (key,)
            ):
                _text(decision_id, "decision ID")
                _text(request, "request")
                attention.append({"feature": key, "kind": "decision", "id": decision_id, "request": request})
        for task_id, since, message, updated in db.execute(
            """SELECT id, stage_since, message, updated FROM task_progress
            JOIN tasks USING(id) WHERE feature=?""",
            (key,),
        ):
            tasks[task_id]["stage_since"] = _timestamp(since) if since is not None else None
            if message is not None:
                tasks[task_id]["update"] = {"message": _text(message, "message"), "at": _timestamp(updated)}
    return installed
