"""Read approved specs from a single local snapshot of the project's base."""

import json
import subprocess
from functools import lru_cache

from .repository import _git
from .verification import validate_baseline
from .workflow import FINAL, _identifier


def base_revision():
    config = subprocess.run(
        ["git", "config", "--get", "seshat.base"], check=False, capture_output=True, text=True, timeout=15
    )
    if config.returncode == 1:
        try:
            return _git("show-ref", "--verify", "--hash", "refs/remotes/origin/HEAD")
        except ValueError:
            return None
    if config.returncode:
        raise ValueError(config.stderr.strip())
    ref = config.stdout.removesuffix("\n")
    try:
        _git("check-ref-format", "--allow-onelevel", ref)
        if not ref.startswith("refs/"):
            ref = _git("rev-parse", "--symbolic-full-name", "--verify", "--end-of-options", ref)
        return _git("show-ref", "--verify", "--hash", ref)
    except ValueError as exc:
        raise ValueError(f"Cannot resolve seshat.base {config.stdout.strip()!r}.") from exc


def _epics():
    # A single wildcard matches one path component. Some remote names contain slashes.
    remotes = _git("remote", errors="replace").splitlines()
    patterns = ["refs/heads/epic/*", "refs/remotes/*/epic/*"]
    patterns.extend(f"refs/remotes/{remote}/epic/*" for remote in remotes if "/" in remote)
    refs = _git("for-each-ref", "--format=%(refname)", *patterns, errors="replace")
    return {ref.rsplit("/", 1)[-1] for ref in refs.splitlines()}


def _files(revision):
    # Only retain nonempty regular files directly inside each feature directory.
    # Git permits arbitrary path bytes. Only ASCII names can identify a spec.
    entries = _git("ls-tree", "-rltz", "--full-tree", revision, "--", "features", errors="replace")
    folders = {}
    for entry in entries.split("\0"):
        if not entry:
            continue
        header, path = entry.split("\t", 1)
        mode, kind, blob, size = header.split()
        parts = path.split("/")
        if len(parts) == 2 and kind == "tree":
            folders[parts[1]] = {}
        elif len(parts) == 3 and mode in ("100644", "100755") and size.isdigit() and int(size):
            folders[parts[1]][parts[2]] = blob
    return folders


def _validate(name, files):
    _identifier(name, "feature name")
    try:
        _git("check-ref-format", f"refs/heads/epic/{name}")
    except ValueError as exc:
        raise ValueError("Invalid epic branch name") from exc
    for filename in ("spec.md", "acceptance.py", "baseline.json"):
        if filename not in files:
            raise ValueError(f"Missing or invalid {filename}")
    try:
        saved = json.loads(_git("cat-file", "blob", files["baseline.json"]))
    except (ValueError, RecursionError) as exc:
        raise ValueError("Cannot read baseline.json") from exc
    validate_baseline(saved, {"spec_blob": files["spec.md"], "acceptance_blob": files["acceptance.py"]})


def discover(revision, local, name=None):
    if not revision:
        return {}
    epics = _epics()
    rows = {}
    for key, files in _files(revision).items():
        if name is not None and name != key:
            continue
        feature = local.get(key)
        if "result.md" in files:
            unfinished = feature and any(t["stage"] not in FINAL for t in feature["tasks"])
            rows[key] = {"name": key, "status": "conflict" if unfinished else "complete"}
            continue
        if feature and feature["closed"]:
            continue
        try:
            _validate(key, files)
        except ValueError as exc:
            rows[key] = {"name": key, "status": "invalid", "reason": str(exc)}
        else:
            if not feature:
                rows[key] = {"name": key, "status": "check_existing" if key in epics else "ready"}
    return rows


@lru_cache(maxsize=1)
def completion_order(revision):
    """Rank first appearances on the base, newest first. Equal ranks share a commit."""
    if not revision:
        return {}
    try:
        if _git("rev-parse", "--is-shallow-repository") == "true":
            return {}
        log = _git(
            "log",
            "--first-parent",
            "--no-show-signature",
            "--no-notes",
            "--no-color",
            "--no-renames",
            "--no-ext-diff",
            "--no-textconv",
            "--diff-filter=A",
            "--format=%H",
            "--name-only",
            "-z",
            revision,
            "--",
            "features/*/result.md",
            errors="replace",
        )
    except (ValueError, OSError, subprocess.TimeoutExpired):
        return {}
    ranks = {}
    rank = 0
    for entry in log.split("\0"):
        parts = entry.lstrip("\n").split("/")
        if len(parts) == 1:
            rank += 1
        elif len(parts) == 3:
            # The oldest addition wins if the result disappeared and came back.
            ranks[parts[1]] = rank
    return ranks
