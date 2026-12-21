"""Compare per-scenario results without silently changing the contract."""

import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .repository import _git
from .runner import run_suite

OUTCOMES = ("passed", "failed", "blocked")


def feature_path(name: str) -> Path:
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", name):
        raise ValueError("Expected a feature name, not a path.")
    root = Path(_git("rev-parse", "--show-toplevel"))
    folder = root / "features" / name
    if folder.resolve() != folder:
        raise ValueError("Feature paths cannot follow symbolic links.")
    return folder


def _identity(folder):
    blobs = {}
    for key, filename in (("spec_blob", "spec.md"), ("acceptance_blob", "acceptance.py")):
        path = folder / filename
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Missing or invalid {path}")
        blobs[key] = _git("hash-object", "--no-filters", str(path))
    return blobs


def _baseline(path, identity):
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"Missing or invalid {path}. Capture a baseline before implementation.")
    return validate_baseline(json.loads(path.read_text()), identity)


def validate_baseline(saved, identity):
    if (
        not isinstance(saved, dict)
        or not isinstance(saved.get("revision"), str)
        or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", saved["revision"])
    ):
        raise ValueError("Invalid baseline revision")
    for key, value in identity.items():
        if saved.get(key) != value:
            raise ValueError(f"{key} differs from baseline. Review changes to the agreed checks.")
    outcomes = saved.get("scenarios")
    if not isinstance(outcomes, dict) or not outcomes or any(s not in OUTCOMES for s in outcomes.values()):
        raise ValueError("Invalid baseline scenarios")
    return saved


def _save(path, data):
    # Publish a whole file only if nobody else has created a baseline.
    with TemporaryDirectory(dir=path.parent) as temp:
        candidate = Path(temp) / "baseline"
        candidate.write_text(json.dumps(data, indent=2) + "\n")
        os.link(candidate, path)


def _remember(name, action, branch, revision, dirty, scenarios=None):
    from .progress import event
    from .store import transaction

    if not branch:
        return
    try:
        if _git("branch", "--show-current") != branch:
            return
        dirty = dirty or bool(_git("status", "--porcelain", "--untracked-files=normal"))
        with transaction(reading=False) as (db, features):
            if name not in features or features[name]["branch"] != branch:
                return
            if scenarios is None:
                details = {"error": "Acceptance checks could not finish."}
            else:
                unmet = {key: status for key, status in scenarios.items() if status != "passed"}
                details = {"counts": _counts(scenarios), "unmet": list(unmet), "outcomes": unmet}
            event(db, name, action, revision=revision, dirty=dirty, **details)
    except (ValueError, OSError, sqlite3.Error, subprocess.TimeoutExpired, RecursionError):
        # A local recording failure must not change the result of a verification command.
        print("seshat: Could not save the check run. Inspect seshat progress.", file=sys.stderr)


def _counts(scenarios):
    return {s: list(scenarios.values()).count(s) for s in OUTCOMES}


def measure(action: str, name: str, cli: Path) -> tuple[dict, int]:
    folder = feature_path(name)
    path = folder / "baseline.json"
    if action == "baseline" and (path.exists() or path.is_symlink()):
        raise ValueError("Baseline already exists. Use feature diff to compare results.")
    identity = _identity(folder)
    revision = _git("rev-parse", "HEAD")
    saved = _baseline(path, identity) if action in {"diff", "report"} else None
    dirty = bool(_git("status", "--porcelain", "--untracked-files=normal"))
    branch = _git("branch", "--show-current") if action != "baseline" else None
    try:
        results = run_suite(folder.parent.parent, folder / "acceptance.py", cli)
    except (ValueError, OSError, subprocess.TimeoutExpired, RecursionError):
        _remember(name, action, branch, revision, dirty)
        raise
    if identity != _identity(folder) or revision != _git("rev-parse", "HEAD"):
        raise ValueError("The revision or agreed files changed during verification.")
    current = results["scenarios"]
    counts = _counts(current)
    report = {"feature": name, "revision": revision, "dirty": dirty, **identity, **results, "counts": counts}
    if action == "baseline":
        if "test_define_the_outcome" in current and current["test_define_the_outcome"] == "blocked":
            raise ValueError("Replace the starter check before recording a baseline.")
        # Keep failure logs out of Git. They may contain local paths or sensitive output.
        _save(path, {"revision": revision, "dirty": dirty, **identity, "scenarios": current})
        return report, 0
    if saved is not None:
        before = saved["scenarios"]
        if current.keys() != before.keys():
            raise ValueError("Scenario IDs differ from the baseline.")
        report.update(
            starting_revision=saved["revision"],
            before=before,
            improved=sorted(k for k, v in current.items() if v == "passed" and before[k] != "passed"),
            regressed=sorted(k for k, v in current.items() if v != "passed" and before[k] == "passed"),
        )
    _remember(name, action, branch, revision, dirty, current)
    return report, 1 if counts["failed"] else 2 if counts["blocked"] else 0
