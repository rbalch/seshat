from collections import Counter
from datetime import UTC, datetime, timedelta
from io import StringIO

import pytest
from rich.console import Console

from seshat.display import dashboard, detail, progress


def render(view, data, width=80, terminal=False, no_color=False):
    stream = StringIO()
    view(
        data,
        Console(
            file=stream,
            width=width,
            height=25,  # Rich falls back to 80 columns under TERM=dumb unless both dimensions are set.
            force_terminal=terminal,
            color_system="truecolor" if terminal else None,
            no_color=no_color,
        ),
    )
    return stream.getvalue()


def task(**changes):
    return {
        "id": "S-05",
        "title": "Check manifest",
        "feature": "rust",
        "owner": "builder-1",
        "stage": "blocked",
        "dependency_stages": {"S-01": "done", "S-02": "canceled", "S-03": "building"},
        "goal": "Build a package",
        "scope": "Include Cargo.toml",
        "checks": ["Run Cargo"],
        "references": ["spec.md"],
        "notes": ["Reviewer requested a fix"],
        "commit": None,
        **changes,
    }


def board(*tasks):
    counts = Counter(t["stage"] for t in tasks)
    return {
        "features": [
            {"name": "rust", "branch": "epic/rust", "closed": False, "tasks": tasks, "counts": counts}
        ]
    }


@pytest.mark.parametrize("width", [42, 80, 105])
def test_snapshot_wraps_long_titles_and_names_each_blocker(width):
    title = "Build the example program in a clean Rust development container without cached dependencies"
    out = render(dashboard, board(task(title=title)), width)
    for word in title.split():
        assert word in out
    for token in ["1 blocked", "S-05", "builder-1", "S-02 (canceled)", "S-03"]:
        assert token in out
    assert "S-01" not in out
    assert all(len(line) <= width for line in out.splitlines())


def test_empty_views():
    assert "No open features" in render(dashboard, {"features": []})
    assert "No tasks yet" in render(dashboard, board())


def test_literal_text_and_terminal_controls():
    record = task(title="[red]plain[/red]", notes=["\x1b[2Jkeep"])
    for view, data in [(dashboard, board(record)), (detail, record)]:
        for out in [render(view, data), render(view, data, terminal=True, no_color=True)]:
            assert "\x1b" not in out
            assert "[red]plain[/red]" in out
        assert "\x1b[" in render(view, data, terminal=True)


def test_detail_includes_brief_and_notes():
    out = render(detail, task())
    for token in [
        "rust",
        "Build a package",
        "Include Cargo.toml",
        "Run Cargo",
        "spec.md",
        "done",
        "building",
        "canceled",
        "Reviewer requested a fix",
    ]:
        assert token in out


def test_discovery_in_narrow_terminal():
    data = board(task())
    data["discovery"] = [
        {"name": "orders", "status": "ready"},
        {"name": "stock", "status": "check_existing"},
        {"name": "sales", "status": "invalid", "reason": "Missing [red]spec.md\x1b[2J"},
    ]
    out = render(dashboard, data, width=32, no_color=True)
    assert "\x1b" not in out
    assert all(len(line) <= 32 for line in out.splitlines())
    for token in ("S-05", "Ready to implement", "orders", "Check existing work", "stock", "[red]spec.md"):
        assert token in out


def test_progress_without_color_at_sixty_columns():
    at = (datetime.now(UTC) - timedelta(minutes=2)).isoformat()
    message = "Testing [red]tax[/red]\x1b[2J"
    data = board(
        task(id="S-02", stage="building", stage_since=at, update={"at": at, "message": message}),
        task(owner=None, stage_since=None, update=None),
        task(
            id="S-06",
            stage="done",
            stage_since=at,
            update={"at": at, "message": "Checking a long list of examples in another worktree."},
        ),
    )
    data["features"][0]["verification"] = {
        "at": at,
        "revision": "1234567890",
        "stale": True,
        "counts": {"passed": 1, "failed": 1, "blocked": 1},
        "unmet": ["test_tax", "test_export"],
        "outcomes": {"test_tax": "failed", "test_export": "blocked"},
    }
    data["filter"] = {"feature": "rust", "hidden": 1}
    data["attention"] = [
        {"kind": "decision", "id": "vat", "feature": "rust", "request": "Choose a rate\x1b]0;title\x07"}
    ]
    event = {"feature": "rust", "at": at, "id": "S-02"}
    data["events"] = [
        dict(event, action="update", owner="builder-1", message=message),
        dict(event, action="reject", reviewer="Sam", reason="Include tax"),
    ]
    out = render(progress, data, width=60, terminal=True, no_color=True)
    assert all(len(line) <= 60 for line in out.splitlines())
    assert "\x1b" not in out and "[2J" not in out and "title" not in out
    for token in (
        "rust",
        "1 other feature hidden",
        "Needs you",
        "Choose a rate",
        "builder-1",
        "Check manifest",
        "Building for 2 min",
        "[red]tax[/red]",
        "Updated 2 min ago",
        "Last update 2 min ago",
        "Blocked (start unknown)",
        "needs S-03",
        "12345678",
        "stale",
        "1 passed",
        "Failed  test_tax",
        "Blocked  test_export",
    ):
        assert token in out
    assert any(line.startswith("  ") and "worktree." in line for line in out.splitlines())
    assert out.index("Recent activity") < out.index("updated S-02") < out.index("Sam requested changes")


def test_progress_distinguishes_missing_and_broken_checks():
    data = board()
    data.update(filter={"feature": None, "hidden": 0}, attention=[], events=[])
    feature = data["features"][0]
    feature["verification"] = None
    assert "No checks recorded" in render(progress, data)
    feature["verification"] = {
        "revision": "12345678",
        "at": "2025-05-01T16:00:00Z",
        "stale": False,
        "error": "Runner failed",
    }
    out = render(progress, data)
    assert "Runner failed" in out and "passed" not in out and "No checks recorded" not in out


def test_progress_with_no_matches():
    data = {"features": [], "filter": {"feature": "other", "hidden": 2}, "attention": [], "events": []}
    out = render(progress, data)
    assert "other    2 other features hidden" in out and "No open features" in out
