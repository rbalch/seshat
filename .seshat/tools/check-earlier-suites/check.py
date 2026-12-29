"""Compare earlier suites using Seshat's public JSON interface."""

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

FEATURES = Path("features")
OUTCOMES = ("passed", "failed", "blocked")


def feature(name):
    path = FEATURES / name
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", name) or path.is_symlink() or not path.is_dir():
        raise ValueError(f"Unknown or invalid feature {name!r}")
    return path


def select(current, requested):
    if FEATURES.is_symlink():
        raise ValueError("Expected a local features directory")
    feature(current)
    names = requested or sorted(
        path.name for path in FEATURES.iterdir() if path.name != current and (path / "result.md").exists()
    )
    if not names:
        raise ValueError("No earlier suites to check")
    seen = {current}
    for name in names:
        if name in seen:
            raise ValueError(f"Current or duplicate feature {name!r}")
        seen.add(name)
        result = feature(name) / "result.md"
        if result.is_symlink() or not result.is_file():
            raise ValueError(f"No result for {name!r}")
    return names


def compare(name):
    run = subprocess.run(
        ["seshat", "feature", "diff", name, "--json"], stdout=subprocess.PIPE, text=True, check=False
    )
    report = json.loads(run.stdout)
    if not isinstance(report, dict):
        raise TypeError("Invalid JSON report")
    if "error" in report or report.get("feature") != name:
        raise ValueError(report.get("error", "Unexpected feature in report"))
    cases = report.get("scenarios")
    if not isinstance(cases, dict) or not cases or any(status not in OUTCOMES for status in cases.values()):
        raise ValueError("Missing or invalid scenarios")
    if run.returncode and all(status == "passed" for status in cases.values()):
        raise ValueError(f"Comparison exited with status {run.returncode}")
    return cases


def summary(counts):
    return "  ".join(f"{counts[key]} {key}" for key in OUTCOMES)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("current", help="Feature under review, excluded from checks")
    parser.add_argument("suites", nargs="*", help="Defaults to all other completed features")
    args = parser.parse_args()
    try:
        names = select(args.current, args.suites)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    totals = Counter()
    errors = 0
    for name in names:
        try:
            cases = compare(name)
        except (OSError, TypeError, ValueError) as exc:
            print(f"{name}  error  {exc}", file=sys.stderr)
            errors += 1
            continue
        counts = Counter(cases.values())
        totals.update(counts)
        print(f"{name}  {summary(counts)}", flush=True)
        for case, outcome in cases.items():
            if outcome != "passed":
                print(f"  {outcome}  {case}")
    suites = "suite" if len(names) == 1 else "suites"
    label = "error" if errors == 1 else "errors"
    print(f"Total  {len(names)} {suites}  {summary(totals)}  {errors} {label}")
    return 1 if errors or totals["failed"] or totals["blocked"] else 0


if __name__ == "__main__":
    sys.exit(main())
