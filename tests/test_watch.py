"""Exercise the screen through Textual's headless terminal and real key bindings."""

import asyncio
from copy import deepcopy

import pytest

from seshat.timeline import counts, timeline
from seshat.watch import Watch

STAMP = "2026-02-01T10:00:00+00:00"


def task(key, stage):
    return {
        "id": key,
        "stage": stage,
        "title": "Refund " + key,
        "owner": "sam",
        "stage_since": STAMP,
        "dependency_stages": {"O-1": "building"} if stage == "blocked" else {},
        "update": None,
        "notes": ["Cover partial refunds"],
        "goal": "Check receipts",
        "scope": "Orders",
        "checks": ["Read a receipt"],
        "references": ["spec"],
        "commit": None,
    }


@pytest.fixture
def data(monkeypatch):
    feature = {
        "name": "orders",
        "closed": False,
        "awaiting_review": False,
        "branch": "epic/orders",
        "pr": None,
        "verification": None,
        "tasks": [task("O-1", "building"), task("O-2", "blocked"), task("O-3", "ready")],
        "counts": {},
    }
    feature["tasks"][0]["update"] = {
        "message": "[bold]Refunds[/bold]\x1b[2J",
        "at": STAMP.replace("10:", "11:"),
    }
    view = {
        "features": [feature],
        "attention": [{"kind": "decision", "request": "Round each line?", "feature": "orders"}],
        "events": [{"action": "claim", "id": "O-1", "owner": "sam", "feature": "orders", "at": STAMP}],
        "filter": {"feature": "orders", "hidden": 1},
        "completed": [],
        "history": [],
        "base": None,
    }
    monkeypatch.setattr("seshat.watch.progress_view", lambda *args, **kw: deepcopy(view))
    return view


def screen(app):
    return "\n".join(line.text.rstrip() for line in app.screen._compositor.render_strips())


def test_selection_refresh_resize_and_details(data, monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    app = Watch("orders")

    async def check():
        async with app.run_test(size=(110, 32)) as pilot:
            await pilot.pause()
            display = screen(app)
            assert "11:00  ● ▶" in display
            assert "[bold]Refunds[/bold]" in display and "[2J" not in display
            assert "needs O-1" in display and "Round each line?" in display
            assert "O-3  Refund O-3" in display and "epic/orders" not in display
            await pilot.press("down")
            assert "11:00  ●   " in screen(app)
            assert app.selected == ("task", "O-2")
            data["features"][0]["tasks"][2]["stage"] = "building"
            app.read()
            await pilot.resize_terminal(60, 32)
            await pilot.pause()
            display = screen(app)
            assert app.selected == ("task", "O-2")
            assert "+1 active" in display and "1 hidden" in display and "q quit" in display
            assert display.index("NEEDS YOU") < display.index("O-2  Refund O-2")
            assert all("╮" in line for line in display.splitlines() if "╭" in line)
            await pilot.press("enter")
            display = screen(app)
            assert "epic/orders" in display and "Cover partial refunds" in display
            assert "O-2  Refund O-2" in display
            data["attention"].clear()
            app.read()
            await pilot.press("end")
            assert "NEEDS YOU" not in screen(app)
            assert "sam claimed O-1" in screen(app)
            await pilot.press("enter")
            assert app.selected == ("task", "O-2") and "▶" in screen(app)
            await pilot.press("q")

    asyncio.run(check())


def test_first_screen_and_history_without_local_tasks(data, monkeypatch):
    data.update(
        features=[],
        attention=[],
        events=[],
        completed=["alpha", "progress"],
        discovery=[{"name": "watch", "status": "ready"}],
        filter={"feature": None, "hidden": 0},
    )
    monkeypatch.setattr("seshat.timeline.completion_order", lambda _: {"progress": 1, "alpha": 2})
    app = Watch()

    async def check():
        async with app.run_test(size=(60, 24)) as pilot:
            await pilot.pause()
            display = screen(app)
            assert "Completed  progress" in display and "Merged" not in display
            assert "No open work" in display and "Ready to start  watch" in display
            assert "alpha" not in display
            await pilot.press("h")
            assert "alpha" in screen(app)
            await pilot.press("h")
            assert "alpha" not in screen(app)

    asyncio.run(check())


def test_live_store_error_and_recovery(data, monkeypatch):
    def failed(*args, **kwargs):
        raise ValueError("Broken fixture")

    monkeypatch.setattr("seshat.watch.progress_view", failed)
    app = Watch("orders")

    async def check():
        async with app.run_test(size=(60, 24)) as pilot:
            await pilot.pause()
            display = screen(app)
            assert "Broken fixture" in display and "Retrying" in display and "No open work" not in display
            monkeypatch.setattr("seshat.watch.progress_view", lambda *args, **kw: data)
            await pilot.pause(1.1)
            assert "O-1" in screen(app) and "Retrying" not in screen(app)

    asyncio.run(check())


def test_closed_feature_task_and_unknown_order(data):
    feature = data["features"].pop()
    feature.update(closed=True, pr="https://github.com/example/orders/pull/41", tasks=[task("O-1", "done")])
    data.update(history=[feature], attention=[], events=[])
    last, items = timeline(data, False)
    assert last == ("Last", "Integrated  O-1  Refund O-1")
    assert items[0].status == "Merged  PR #41"
    data["filter"]["feature"] = None
    assert timeline(data, False)[0] == ("Completed", "orders")


def test_counts_distinguish_stale_broken_and_unmet(data):
    feature = data["features"][0]
    assert counts(feature)[1] == "No checks recorded"
    feature["verification"] = {"error": "broken", "stale": True}
    assert counts(feature)[1] == "Check run failed  stale"
    feature["verification"] = {"counts": {"passed": 1, "failed": 1, "blocked": 1}, "stale": True}
    assert counts(feature)[1] == "Checks passed 1 of 3  1 failed  1 blocked  stale"


def test_narrow_screen_keeps_counts_with_labels(data):
    data["features"][0]["verification"] = {"counts": {"passed": 1, "failed": 1, "blocked": 1}, "stale": True}
    app = Watch("orders")

    async def check():
        async with app.run_test(size=(60, 24)) as pilot:
            await pilot.pause()
            display = screen(app)
            assert "Checks passed 1 of 3" in display
            assert "1 failed" in display and "1 blocked" in display and "stale" in display

    asyncio.run(check())


def test_activity_follows_reassignment_without_resetting_stage_time(data):
    feature = data["features"][0]
    feature["tasks"][0].update(owner="alex", update=None)
    feature["tasks"][2]["stage_since"] = STAMP.replace("10:", "11:")
    latest = STAMP.replace("10:", "12:")
    data["events"] = [
        {"action": "decision", "id": "O-3", "at": STAMP.replace("10:", "13:")},
        {"action": "reassign", "id": "O-1", "at": latest},
        *data["events"],
    ]
    _, items = timeline(data, False)
    current = max(items, key=lambda item: item.at)
    assert current.task["id"] == "O-1" and current.at == latest
    assert current.task["stage_since"] == STAMP


def test_initial_layout_scrolls_to_active_work_with_long_completed_updates(data):
    feature = data["features"][0]
    done = [task(f"D-{n}", "done") for n in range(6)]
    for row in done:
        row["update"] = {"message": "A long update " * 10, "at": STAMP}
    feature["tasks"] = done + feature["tasks"]
    app = Watch()

    async def check():
        async with app.run_test(size=(112, 30)) as pilot:
            await pilot.pause()
            assert "11:00  ● ▶" in screen(app)
            await pilot.press("up")
            assert "Latest update" in screen(app)
            await pilot.resize_terminal(60, 24)
            await pilot.pause()
            assert "▶" in screen(app) and "q quit" in screen(app)

    asyncio.run(check())
