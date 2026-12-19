import json

import pytest

from seshat import orchestration as flow
from seshat.repository import _git
from seshat.verification import _identity


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    _git("init", "-q", "-b", "main")
    folder = tmp_path / "features" / "sample"
    folder.mkdir(parents=True)
    (folder / "spec.md").write_text("A spec")
    (folder / "acceptance.py").write_text("import unittest")
    (folder / "baseline.json").write_text(
        json.dumps({"revision": "f" * 40, "scenarios": {"test_a": "failed"}, **_identity(folder)})
    )
    _git("add", ".")
    _git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "spec")
    return folder


def test_start_preconditions(repo):
    (repo / "pending").touch()
    with pytest.raises(ValueError, match="clean"):
        flow.start("sample")
    assert _git("branch", "--list", "epic/sample") == ""
    (repo / "pending").unlink()
    assert flow.start("sample")["created"]
    assert not flow.start("sample")["created"]
    assert _git("branch", "--show-current") == "main"


def test_unrelated_branch_untouched(repo):
    _git("branch", "epic/sample")
    before = _git("rev-parse", "epic/sample")
    with pytest.raises(ValueError, match="epic/sample"):
        flow.start("sample")
    assert before == _git("rev-parse", "epic/sample")
    assert flow.next_actions() == {"actions": []}


def test_resume_checks_registered_branch(repo):
    flow.start("sample")
    _git("switch", "-q", "epic/sample")
    (repo / "baseline.json").unlink()
    _git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qam", "remove")
    _git("switch", "-q", "main")
    with pytest.raises(ValueError, match="baseline"):
        flow.start("sample")
