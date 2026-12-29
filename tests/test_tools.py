import json
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from types import SimpleNamespace

import pytest

from seshat import observations, tools
from seshat.cli import main
from seshat.repository import _git
from seshat.store import transaction

BRIEF = {
    "activity": "preview",
    "feature": "orders",
    "goal": "Preview the PR",
    "steps": ["Check the report", "Show the draft"],
    "inputs": [],
    "variation": "Local only",
    "evidence": "features/orders/result.md",
}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    _git("init", "-q", "-b", "main")
    return tmp_path


def install(repo, command):
    folder = repo / ".seshat/tools/preview"
    folder.mkdir(parents=True)
    (folder / "tool.toml").write_text(
        'description = "Preview a PR"\nwhen = "Before review"\ncommand = ' + json.dumps(command)
    )


def test_parallel_counts_leave_tasks_alone(repo):
    install(repo, [sys.executable, "-c", "import sys; sys.exit(int(sys.argv[1]))"])
    codes = [0, 5, 0] * 4
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(lambda code: tools.run("preview", [str(code)]), codes)) == codes
    assert tools.show("preview")["runs"] == {"passed": 8, "failed": 4}
    assert not (repo / ".git/seshat").exists()
    with transaction(reading=False, create=True) as (_, features):
        assert features == {}


def test_broken_counter_preserves_streams_and_arguments(repo, monkeypatch, capfd):
    install(repo, [sys.executable, "-c", "import sys; print(sys.argv[1:]); sys.exit(9)"])
    (repo / ".git/seshat-tools.sqlite3").write_bytes(b"broken")
    args = ["--help", "--", "", "--json"]
    monkeypatch.setattr(sys, "argv", ["seshat", "tool", "run", "preview", "--", *args])
    assert main() == 9
    assert capfd.readouterr() == (f"{args!r}\n", "")


def test_launch_error_stays_on_stderr(repo, monkeypatch, capsys):
    install(repo, [str(repo / "missing")])
    monkeypatch.setattr(sys, "argv", ["seshat", "tool", "run", "preview", "--", "--json"])
    assert main() != 0
    out, err = capsys.readouterr()
    assert not out and "preview" in err and "missing" in err


@pytest.mark.parametrize("command", [[], [" "], ["echo", 2], ["echo", ""], "echo"])
def test_bad_command_names_the_tool(repo, command):
    install(repo, command)
    with pytest.raises(ValueError, match="preview"):
        tools.catalog()


def test_redirected_project_root(repo):
    (repo / ".seshat").symlink_to(repo)
    for action in (tools.catalog, observations.retro, lambda: observations.observe(BRIEF)):
        with pytest.raises(ValueError, match=".seshat"):
            action()
    assert not (repo / "observations").exists()


@pytest.mark.parametrize("bad", [{"id": "mine"}, {"inputs": None}, {"steps": [" "]}, {"goal": 4}, []])
def test_bad_observation_creates_nothing(repo, bad):
    with pytest.raises(ValueError):
        observations.observe(BRIEF | bad if isinstance(bad, dict) else bad)
    assert not (repo / ".seshat").exists()


def test_parallel_dismissals_and_replacement(repo):
    target = observations.observe(BRIEF)["id"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(lambda reason: observations.dismiss(target, reason), ["Wrong", "Duplicate"]))
    assert len({r["id"] for r in rows}) == 2
    group = observations.retro()["activities"]["preview"]
    assert group["count"] == 0 and len(group["dismissals"]) == 2
    with pytest.raises(ValueError):
        observations.dismiss(rows[0]["id"], "Undo")
    observations.observe(BRIEF)
    assert observations.retro()["activities"]["preview"]["count"] == 1


def test_id_collision_leaves_original_intact(repo, monkeypatch):
    key = observations.observe(BRIEF)["id"]
    monkeypatch.setattr(observations, "uuid4", lambda: SimpleNamespace(hex=key))
    with pytest.raises(FileExistsError):
        observations.dismiss(key, "Duplicate")
    assert observations.retro()["activities"]["preview"]["count"] == 1


@pytest.mark.parametrize(
    "row",
    [
        BRIEF | {"id": "other"},
        BRIEF | {"id": "broken", "steps": []},
        {"id": "broken", "target": "missing", "reason": "Wrong"},
        {"id": "broken", "target": "broken", "reason": "Wrong"},
    ],
)
def test_retro_names_the_damaged_record(repo, row):
    observations.observe(BRIEF)
    (repo / ".seshat/observations/broken.json").write_text(json.dumps(row))
    with pytest.raises(ValueError, match="broken.json"):
        observations.retro()


def test_redirected_record_is_never_a_target(repo):
    key = observations.observe(BRIEF)["id"]
    path = repo / f".seshat/observations/{key}.json"
    path.symlink_to(path.rename(repo / "away"))
    with pytest.raises(ValueError, match=key):
        observations.dismiss(key, "Wrong")
    with pytest.raises(ValueError, match=key):
        observations.retro()
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize("bad", [b"broken", -1, None, 1.5])
def test_damaged_count_rejects_both_views(repo, monkeypatch, capsys, bad):
    install(repo, [sys.executable, "-c", "pass"])
    assert tools.run("preview", []) == 0
    with closing(sqlite3.connect(repo / ".git/seshat-tools.sqlite3")) as db, db:
        db.execute("UPDATE runs SET passed = ?", (bad,))
    # A later run should not turn a damaged value into a plausible count.
    assert tools.run("preview", []) == 0
    argv = ["seshat", "tool", "show", "preview"]
    monkeypatch.setattr(sys, "argv", [*argv, "--json"])
    assert main() != 0
    assert "preview" in json.loads(capsys.readouterr().out)["error"]
    monkeypatch.setattr(sys, "argv", argv)
    assert main() != 0
    out, err = capsys.readouterr()
    assert not out and "preview" in err
