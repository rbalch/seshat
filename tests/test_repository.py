import json
import sqlite3
import subprocess
from argparse import Namespace
from contextlib import closing

import pytest

from seshat import orchestration, store
from seshat.repository import integrated_commit


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")

    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()

    git("init", "-q", "-b", "epic/demo")
    git(
        "-c",
        "user.name=Demo",
        "-c",
        "user.email=demo@example.invalid",
        "commit",
        "-qm",
        "start",
        "--allow-empty",
    )
    return git


def test_commit_ids_cannot_resolve_to_branches(repo):
    repo("branch", "deadbeef")
    with pytest.raises(ValueError):
        integrated_commit("epic/demo", "deadbeef")
    head = repo("rev-parse", "HEAD")
    assert integrated_commit("epic/demo", head[:12]) == head
    with pytest.raises(ValueError):
        integrated_commit("epic/missing", head)
    with pytest.raises(ValueError):
        integrated_commit("epic/demo", repo("rev-parse", "HEAD^{tree}"))


@pytest.mark.parametrize("damage", ["missing", "truncated", "invalid"])
def test_broken_store_does_not_look_empty(repo, tmp_path, damage):
    store.run(Namespace(group="feature", action="create", name="demo", branch="epic/demo"))
    path = tmp_path / ".git" / "seshat" / store.DB
    if damage == "missing":
        path.unlink()
    else:
        path.write_bytes(b"" if damage == "truncated" else b"bad data")
    with pytest.raises(ValueError, match="task database"):
        store.run(Namespace(group="tasks", feature=None))


PR = "https://github.com/example/project/pull/33"


def feature(action, **kwargs):
    return store.run(Namespace(group="feature", action=action, name="demo", **kwargs))


def dashboard():
    return store.run(Namespace(group="tasks", feature="demo"))["features"][0]


def brief(key):
    return {
        "id": key,
        "title": "Result",
        "goal": "Write result",
        "scope": "Output file",
        "checks": ["Read result"],
        "references": ["spec.md"],
        "depends_on": [],
    }


@pytest.fixture
def legacy(repo, tmp_path):
    path = tmp_path / ".git" / "seshat" / store.DB
    path.parent.mkdir()
    state = {"stage": "done", "commit": repo("rev-parse", "HEAD"), "owner": "dev", "notes": ["r approved"]}
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE features(name TEXT PRIMARY KEY, branch TEXT NOT NULL, closed INTEGER NOT NULL);
            CREATE TABLE tasks(id TEXT PRIMARY KEY, feature TEXT NOT NULL REFERENCES features(name),
                               brief TEXT NOT NULL, state TEXT NOT NULL);
            INSERT INTO features VALUES ('demo', 'epic/demo', 1);
        """)
        db.execute(
            "INSERT INTO tasks VALUES ('D1', 'demo', ?, ?)", (json.dumps(brief("D1")), json.dumps(state))
        )
    return path


def test_legacy_migration_preserves_history_and_only_writes_on_success(repo, legacy):
    original = legacy.read_bytes()
    before = dashboard()
    assert before["closed"] and before["pr"] is before["review_commit"] is None
    assert not before["awaiting_review"]
    assert orchestration.next_actions()["actions"] == []
    head = repo("rev-parse", "HEAD")
    with pytest.raises(ValueError, match="closed"):
        feature("review", pr=PR, commit=head)
    assert legacy.read_bytes() == original
    feature("reopen")
    assert dashboard() == {**before, "closed": False}
    feature("review", pr=PR, commit=head[:12])
    assert dashboard()["review_commit"] == head
    feature("close", merged_pr=PR)
    assert dashboard() == {**before, "pr": PR, "review_commit": head}


def test_canceling_follow_up_still_requires_fresh_handoff(repo, legacy):
    feature("reopen")
    head = repo("rev-parse", "HEAD")
    feature("review", pr=PR, commit=head)
    with pytest.raises(ValueError, match="already exists"):
        store.run(Namespace(group="task", action="create", feature="demo", brief=brief("D1")))
    assert dashboard()["awaiting_review"]
    store.run(Namespace(group="task", action="create", feature="demo", brief=brief("D2")))
    store.run(Namespace(group="task", action="cancel", id="D2", reason="Withdrawn"))
    assert dashboard()["pr"] == PR and not dashboard()["awaiting_review"]
    assert orchestration.next_actions()["actions"][0]["action"] == "report"
    with pytest.raises(ValueError, match="handoff"):
        feature("close", merged_pr=PR)
    feature("review", pr=PR, commit=head)
    assert dashboard()["awaiting_review"]


def test_review_requires_landed_work_and_a_pr(repo):
    feature("create", branch="epic/demo")
    head = repo("rev-parse", "HEAD")
    with pytest.raises(ValueError, match="already open"):
        feature("reopen")
    with pytest.raises(ValueError, match="no linked PR"):
        feature("close", merged_pr=PR)
    with pytest.raises(ValueError, match="landed"):
        feature("review", pr=PR, commit=head)
    store.run(Namespace(group="task", action="create", feature="demo", brief=brief("D1")))
    store.run(Namespace(group="task", action="cancel", id="D1", reason="Withdrawn"))
    with pytest.raises(ValueError, match="landed"):
        feature("review", pr=PR, commit=head)
    assert dashboard()["pr"] is None


def test_missing_review_branch_keeps_other_actions_and_history(repo, legacy):
    feature("reopen")
    head = repo("rev-parse", "HEAD")
    for url in (" ", "33", PR + "#comment", "https://example.com"):
        with pytest.raises(ValueError):
            feature("review", pr=url, commit=head)
    feature("review", pr=PR, commit=head)
    repo("branch", "-m", "other")
    store.run(Namespace(group="feature", action="create", name="other", branch="other"))
    assert dashboard()["review_commit"] == head and not dashboard()["awaiting_review"]
    result = orchestration.next_actions()
    assert "epic/demo" in result["error"]
    assert {"action": "plan", "feature": "other", "branch": "other"} in result["actions"]
    with pytest.raises(ValueError, match="handoff"):
        feature("close", merged_pr=PR)


def test_base_result_preserves_review_until_local_close(repo, legacy, tmp_path):
    feature("reopen")
    head = repo("rev-parse", "HEAD")
    feature("review", pr=PR, commit=head)
    folder = tmp_path / "features/demo"
    folder.mkdir(parents=True)
    (folder / "result.md").write_text("Delivered")
    repo("switch", "-qc", "main")
    repo("add", "features")
    repo("-c", "user.name=Demo", "-c", "user.email=a@example.invalid", "commit", "-qm", "result")
    repo("config", "seshat.base", "refs/heads/main")
    before = legacy.read_bytes()
    assert orchestration.task_view()["features"][0]["awaiting_review"]
    for name in (None, "demo"):
        assert orchestration.next_actions(name)["actions"] == [
            {"action": "await_review", "feature": "demo", "branch": "epic/demo", "pr": PR}
        ]
    assert legacy.read_bytes() == before
    feature("close", merged_pr=PR)
    assert orchestration.task_view() == {"features": []}
    assert orchestration.next_actions() == {"actions": []}
    history = orchestration.task_view(history=True)
    assert history["features"][0]["review_commit"] == head
    assert history["discovery"] == [{"name": "demo", "status": "complete"}]


def test_base_result_hides_finished_work_without_closing_it(repo, legacy, tmp_path):
    feature("reopen")
    folder = tmp_path / "features/demo"
    folder.mkdir(parents=True)
    (folder / "result.md").write_text("Delivered")
    repo("add", "features")
    repo("-c", "user.name=Demo", "-c", "user.email=a@example.invalid", "commit", "-qm", "result")
    repo("update-ref", "refs/remotes/origin/HEAD", "HEAD")
    assert orchestration.task_view() == {"features": []}
    assert orchestration.next_actions("demo") == {"actions": []}
    assert not dashboard()["closed"]


def test_missing_base_stays_visible_for_closed_feature(repo, legacy):
    repo("config", "seshat.base", "refs/heads/absent")
    result = orchestration.next_actions("demo")
    assert "refs/heads/absent" in result["error"]
    assert result["actions"] == []
