from collections import Counter
from io import StringIO

import pytest
from rich.console import Console

from seshat.display import dashboard, detail


def render(view, data, width=80, terminal=False, no_color=False):
    stream = StringIO()
    view(
        data,
        Console(
            file=stream,
            width=width,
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
