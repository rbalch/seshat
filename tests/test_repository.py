import subprocess
from argparse import Namespace

import pytest

from seshat import store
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
