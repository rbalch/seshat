"""Append project observations and group the evidence by activity."""

import json
from pathlib import Path
from uuid import uuid4

from . import tools
from .verification import _save
from .workflow import _identifier, _strings, _text

FIELDS = {"activity", "feature", "goal", "steps", "inputs", "variation", "evidence"}


def _validate(brief):
    if not isinstance(brief, dict) or brief.keys() != FIELDS:
        raise ValueError("Expected an observation with fields " + ", ".join(sorted(FIELDS)))
    for field in ("activity", "feature"):
        _identifier(brief[field], field)
    for field in ("goal", "variation", "evidence"):
        _text(brief[field], field)
    _strings(brief["steps"], "steps")
    _strings(brief["inputs"], "inputs", allow_empty=True)


def _folder() -> Path:
    return tools.directory(tools.root(), ".seshat", "observations")


def _append(folder, brief):
    row = brief | {"id": uuid4().hex}
    folder.mkdir(parents=True, exist_ok=True)
    _save(folder / f"{row['id']}.json", row)
    return row


def observe(brief):
    _validate(brief)
    return _append(_folder(), brief)


def _read(path):
    try:
        if path.is_symlink() or not path.is_file():
            raise ValueError("Expected a regular file")
        row = json.loads(path.read_bytes())
        _identifier(path.stem, "record ID")
        if not isinstance(row, dict) or row.get("id") != path.stem:
            raise ValueError("Record ID must match the file name")
        if row.keys() == {"id", "target", "reason"}:
            _identifier(row["target"], "target")
            _text(row["reason"], "reason")
        else:
            _validate({k: v for k, v in row.items() if k != "id"})
        return row
    except (ValueError, OSError, RecursionError) as exc:
        raise ValueError(f"{path.name}: {exc}") from exc


def dismiss(key, reason):
    _identifier(key, "observation ID")
    _text(reason, "reason")
    folder = _folder()
    target = _read(folder / f"{key}.json")
    if "activity" not in target:
        raise ValueError(f"{key} is not an observation")
    return _append(folder, {"target": key, "reason": reason})


def retro():
    available = {row["name"] for row in tools.catalog()}
    folder = _folder()
    groups = {}
    by_id = {}
    dismissals = []
    if folder.exists():
        for path in sorted(folder.iterdir()):
            if path.suffix != ".json":
                continue
            row = _read(path)
            if "target" in row:
                dismissals.append(row)
            else:
                group = groups.setdefault(row["activity"], {"observations": [], "dismissals": []})
                group["observations"].append(row)
                by_id[row["id"]] = group

    # A dismissal may sort before its observation or arrive on another branch.
    dismissed = set()
    for row in dismissals:
        target = row["target"]
        if target not in by_id:
            raise ValueError(f"{row['id']}.json: Unknown observation {target}")
        by_id[target]["dismissals"].append(row)
        dismissed.add(target)
    for name, group in groups.items():
        features = sorted({r["feature"] for r in group["observations"] if r["id"] not in dismissed})
        status = "candidate" if len(features) >= 3 else "collecting"
        group.update(
            features=features, count=len(features), status="available" if name in available else status
        )
    return {"activities": dict(sorted(groups.items()))}
