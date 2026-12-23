import json
import sqlite3
from argparse import Namespace
from contextlib import closing
from datetime import UTC, datetime

import pytest

from seshat import progress
from seshat.cli import main
from seshat.orchestration import progress_view
from seshat.repository import _git, common_dir
from seshat.store import DB, run
from seshat.verification import _remember


def task(action, **args):
    return run(Namespace(group="task", action=action, **args))


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    _git("init", "-q", "-b", "main")
    _git(
        "-c", "user.name=Test", "-c", "user.email=a@example.invalid", "commit", "--allow-empty", "-qm", "init"
    )
    run(Namespace(group="feature", action="create", name="cart", branch="main"))
    brief = {
        "id": "A",
        "title": "Add",
        "goal": "Add items",
        "scope": "Cart",
        "checks": ["Add"],
        "references": ["spec"],
    }
    for key, needs in (("A", []), ("B", ["A"])):
        task("create", feature="cart", brief=dict(brief, id=key, depends_on=needs))
    return common_dir() / "seshat" / DB


def test_event_failure_rolls_back_task(repo):
    before = progress_view()
    with closing(sqlite3.connect(repo)) as db, db:
        db.execute("""CREATE TRIGGER refuse BEFORE INSERT ON events
                      BEGIN SELECT RAISE(ABORT, 'no space'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="no space"):
        task("claim", id="A", owner="sam")
    assert progress_view() == before


def test_dependency_edit_starts_only_the_new_stage(repo):
    original = progress_view()["features"][0]["tasks"][1]
    task("cancel", id="A", reason="out of scope")
    blocked = progress_view()["features"][0]["tasks"][1]
    assert blocked["stage_since"] == original["stage_since"]
    task("dependencies", id="B", remove="A", replace=None)
    view = progress_view()
    ready = view["features"][0]["tasks"][1]
    assert ready["stage"] == "ready"
    assert ready["stage_since"] == view["events"][0]["at"]
    assert view["events"][0]["depends_on"] == []


def test_last_check_outlives_recent_events_with_identical_times(repo, monkeypatch):
    class Clock(datetime):
        @staticmethod
        def now(tz):
            return datetime(2026, 1, 1, tzinfo=UTC)

    monkeypatch.setattr(progress, "datetime", Clock)
    revision = _git("rev-parse", "HEAD")
    _remember("cart", "verify", "main", revision, False, {"test_add": "blocked"})
    task("claim", id="A", owner="sam")
    for i in range(52):
        task("update", id="A", owner="sam", message=str(i))
    view = progress_view()
    assert [e["message"] for e in view["events"]] == [str(i) for i in range(51, 1, -1)]
    feature = view["features"][0]
    assert feature["verification"]["outcomes"] == {"test_add": "blocked"}
    assert feature["tasks"][0]["update"]["message"] == "51"


def test_closed_feature_stays_out_of_all_sections(repo):
    task("cancel", id="A", reason="deferred")
    task("cancel", id="B", reason="deferred")
    run(Namespace(group="feature", action="close", name="cart", merged_pr=None))
    for name in (None, "cart"):
        data = progress_view(name)
        assert not any(data[k] for k in ("features", "attention", "events"))
        assert data["filter"]["hidden"] == 0


def test_bad_base_keeps_local_progress(repo):
    _git("config", "seshat.base", "refs/heads/missing")
    data = progress_view("cart")
    assert "missing" in data["error"]
    assert data["features"][0]["name"] == "cart"
    assert data["events"][0]["id"] == "B"


@pytest.mark.parametrize(
    "command",
    [
        "DROP TABLE decisions",
        "UPDATE events SET action='update', details='{}'",
        'UPDATE events SET action=\'update\', details=\'{"id":"A","owner":"sam"}\'',
        "UPDATE events SET action='verify', details='{\"counts\":{}}'",
        "UPDATE events SET details='null'",
        "UPDATE task_progress SET stage_since='unknown'",
    ],
)
def test_damaged_progress_is_one_json_error(repo, monkeypatch, capsys, command):
    with closing(sqlite3.connect(repo)) as db, db:
        db.execute(command)
    monkeypatch.setattr("sys.argv", ["seshat", "progress", "--json"])
    assert main() != 0
    assert json.loads(capsys.readouterr().out)["error"]
    monkeypatch.setattr("sys.argv", ["seshat", "progress"])
    assert main() != 0
    output = capsys.readouterr()
    assert not output.out and output.err.startswith("seshat:")


@pytest.mark.parametrize("broken", [False, True])
def test_edits_during_checks_mark_only_the_snapshot_stale(repo, monkeypatch, tmp_path, broken):
    from seshat import verification

    def checks(*args):
        (tmp_path / "edited").touch()
        if broken:
            raise ValueError("private failure")
        return {"scenarios": {"test_add": "passed"}, "evidence": {}}

    monkeypatch.setattr(verification, "run_suite", checks)
    monkeypatch.setattr(verification, "_identity", lambda folder: {})
    if broken:
        with pytest.raises(ValueError, match="private failure"):
            verification.measure("verify", "cart", tmp_path)
    else:
        report, code = verification.measure("verify", "cart", tmp_path)
        assert code == 0 and not report["dirty"]
    data = progress_view()
    assert data["features"][0]["verification"]["stale"]
    assert "private failure" not in str(data)


def test_broken_run_that_switches_branch_cannot_replace_results(repo, monkeypatch, tmp_path):
    from seshat import verification

    def checks(*args):
        _git("switch", "-qc", "other")
        raise ValueError("broken")

    monkeypatch.setattr(verification, "run_suite", checks)
    monkeypatch.setattr(verification, "_identity", lambda folder: {})
    before = progress_view()
    with pytest.raises(ValueError, match="broken"):
        verification.measure("verify", "cart", tmp_path)
    assert progress_view() == before


@pytest.mark.parametrize("args", [[], ["--feature", "cart"], ["--feature", "absent"]])
def test_watch_json_matches_progress(repo, monkeypatch, capsys, args):
    def output(command):
        monkeypatch.setattr("sys.argv", ["seshat", command, "--json", *args])
        return main(), capsys.readouterr()

    assert output("watch") == output("progress")
    repo.write_bytes(b"broken")
    assert output("watch") == output("progress")


def test_watch_keeps_closed_work_without_attention(repo):
    task("claim", id="A", owner="alex")
    task("submit", id="A")
    task("approve", id="A", reviewer="sam")
    head = _git("rev-parse", "HEAD")
    task("integrate", id="A", commit=head)
    task("cancel", id="B", reason="deferred")
    pr = "https://github.com/example/cart/pull/15"
    run(Namespace(group="feature", action="review", name="cart", pr=pr, commit=head))
    assert progress_view(with_history=True)["attention"][0]["kind"] == "pr"
    run(Namespace(group="feature", action="close", name="cart", merged_pr=pr))
    data = progress_view("cart", with_history=True)
    assert not data["features"] and not data["attention"] and not data["events"]
    assert data["history"][0]["tasks"][0]["stage_since"]
    assert not progress_view("other", with_history=True)["history"]


def test_completion_order_follows_first_addition_and_caches_until_base_moves(repo, tmp_path):
    from seshat.discovery import completion_order

    _git("config", "seshat.base", "refs/heads/main")

    def add(*names):
        for name in names:
            path = tmp_path / "features" / name / "result.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("done")
        _git("add", ".")
        _git("-c", "user.name=Test", "-c", "user.email=a@example.invalid", "commit", "-qm", "results")
        return progress_view(with_history=True)["base"]

    _git("config", "log.showSignature", "true")
    first = add("a")
    assert completion_order(first) == {"a": 1}
    assert completion_order(first) is completion_order(first)
    add("b", "c")
    (tmp_path / "features/a/result.md").unlink()
    add("d")
    order = completion_order(add("a"))
    assert order["d"] < order["b"] == order["c"] < order["a"]
    assert progress_view("a", with_history=True)["completed"] == ["a"]
    assert completion_order(None) == {}


def test_watch_closes_only_the_review_it_checked(repo):
    from seshat.store import close_review
    from seshat.watch_pr import Review

    task("claim", id="A", owner="sam")
    task("submit", id="A")
    task("approve", id="A", reviewer="alex")
    head = _git("rev-parse", "HEAD")
    task("integrate", id="A", commit=head)
    task("cancel", id="B", reason="deferred")

    def handoff():
        run(
            Namespace(
                group="feature",
                action="review",
                name="cart",
                pr="https://github.com/example/shop/pull/5",
                commit=head,
            )
        )
        return Review.from_feature(progress_view(with_history=True)["features"][0])

    first = handoff()
    second = handoff()
    assert "review_seq" not in progress_view()["features"][0]
    assert not close_review(first)
    assert progress_view()["features"][0]["awaiting_review"]
    _git(
        "-c", "user.name=Test", "-c", "user.email=a@example.invalid", "commit", "--allow-empty", "-qm", "fix"
    )
    with pytest.raises(ValueError, match="current review"):
        close_review(second)
    head = _git("rev-parse", "HEAD")
    third = handoff()
    assert not close_review(second)
    assert close_review(third)
    assert not close_review(third)
    assert not progress_view()["features"]
