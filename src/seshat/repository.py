"""Read Git's local refs without switching branches or merging code."""

import os
import re
import subprocess
from pathlib import Path


def _git(*args: str, errors: str = "strict") -> str:
    # Reading objects in a partial clone must not trigger a fetch.
    result = subprocess.run(
        ["git", *args],
        check=False,
        capture_output=True,
        text=True,
        errors=errors,
        timeout=15,
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
    )
    if result.returncode:
        raise ValueError(result.stderr.strip() or "Git could not resolve the requested revision.")
    return result.stdout.rstrip("\n")


def common_dir() -> Path:
    return Path(_git("rev-parse", "--path-format=absolute", "--git-common-dir"))


def require_branch(branch: str) -> None:
    ref = f"refs/heads/{branch}"
    try:
        _git("check-ref-format", ref)
        _git("show-ref", "--verify", "--quiet", ref)
    except ValueError as exc:
        raise ValueError(f"Local branch {branch!r} does not exist.") from exc


def branch_tip(branch: str) -> str:
    return _git("show-ref", "--verify", "--hash", f"refs/heads/{branch}")


def resolve_commit(commit: str) -> str:
    if not re.fullmatch(r"[0-9a-fA-F]{4,64}", commit):
        raise ValueError("Supply a Git commit ID.")
    # Revision names can be hex too. Only accept an unambiguous object ID.
    matches = _git("rev-parse", f"--disambiguate={commit}").splitlines()
    if len(matches) != 1:
        raise ValueError(f"Unknown or ambiguous commit ID {commit!r}.")
    sha = matches[0]
    if _git("cat-file", "-t", sha) != "commit":
        raise ValueError(f"{commit!r} does not identify a commit.")
    return sha


def require_ancestor(sha: str, tip: str, branch: str) -> None:
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", sha, tip],
        check=False,
        capture_output=True,
        text=True,
        timeout=15,
    )
    if result.returncode == 1:
        raise ValueError(f"Commit {sha} has not landed on {branch}.")
    if result.returncode:
        raise ValueError(result.stderr.strip() or "Git failed to check ancestry.")


def integrated_commit(branch: str, commit: str) -> str:
    require_branch(branch)
    sha = resolve_commit(commit)
    require_ancestor(sha, branch_tip(branch), branch)
    return sha
