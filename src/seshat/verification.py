"""Compare per-scenario results without silently changing the contract."""

import json
import os
import re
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


def measure(action: str, name: str, cli: Path) -> tuple[dict, int]:
    folder = feature_path(name)
    path = folder / "baseline.json"
    if action == "baseline" and (path.exists() or path.is_symlink()):
        raise ValueError("Baseline already exists. Use feature diff to compare results.")
    identity = _identity(folder)
    revision = _git("rev-parse", "HEAD")
    saved = _baseline(path, identity) if action == "diff" else None
    dirty = bool(_git("status", "--porcelain", "--untracked-files=normal"))
    results = run_suite(folder.parent.parent, folder / "acceptance.py", cli)
    if identity != _identity(folder) or revision != _git("rev-parse", "HEAD"):
        raise ValueError("The revision or agreed files changed during verification.")
    current = results["scenarios"]
    counts = {s: list(current.values()).count(s) for s in OUTCOMES}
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
    return report, 1 if counts["failed"] else 2 if counts["blocked"] else 0
