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


def test_handoff_order_and_cancellation(monkeypatch):
    sample = {
        "name": "abc",
        "branch": "custom",
        "tasks": [
            {
                "stage": "blocked",
                "id": "A",
                "owner": None,
                "title": "A",
                "dependency_stages": {"B": "canceled"},
            },
            {"stage": "approved", "id": "C", "owner": "b", "title": "C", "dependency_stages": {}},
        ],
    }
    monkeypatch.setattr(flow, "_features", lambda: [sample])
    monkeypatch.setattr(flow, "rule_actions", lambda name, branch: [])
    rows = flow.next_actions()["actions"]
    assert [r["action"] for r in rows] == ["integrate", "replan"]
    assert rows[1]["waiting_on"] == {"B": "canceled"}


def test_report_rechecks_commits(repo, monkeypatch):
    from seshat import verification

    flow.start("sample")
    _git("switch", "-q", "epic/sample")
    monkeypatch.setattr(
        flow,
        "_open",
        lambda name: {"branch": "epic/sample", "tasks": [{"id": "A", "stage": "done", "commit": "f" * 40}]},
    )
    monkeypatch.setattr(verification, "measure", lambda *args: ({"dirty": False}, 0))
    report, code = flow.report("sample", "seshat")
    assert code == 1
    assert not report["ready"]
    assert "A:" in report["reasons"][0]


def test_committed_actions_and_repair(repo):
    from seshat import controls, ledger

    def land():
        _git("add", ".")
        _git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "change")
        return [a["action"] for a in flow.next_actions("sample")["actions"]]

    flow.start("sample")
    _git("switch", "-q", "epic/sample")
    finding = {
        "feature": "sample",
        "rule": "output",
        "kind": "checkable",
        "source": "features/sample/spec.md",
        "evidence": "Extra output.",
        "correction": "Use stderr.",
    }
    rows = [ledger.record(dict(finding, occurrence=key)) for key in ("a", "b", "c")]
    assert land() == ["promote", "plan"]
    control = {
        "rule": "output",
        "source": finding["source"],
        "findings": [row["id"] for row in rows],
        "target": "validator",
        "decision": "Reuse the validator.",
        "proof": "ignored.py",
    }
    path = repo.parents[1] / "ledger/controls/output.json"
    path.parent.mkdir()
    path.write_text(json.dumps(control))
    ledger.record(dict(finding, occurrence="c"))
    ledger.record(dict(finding, occurrence="d", feature="other"))
    assert land() == ["plan"]
    escape = ledger.record(dict(finding, occurrence="e", kind="covered", source="test_output"))
    assert land() == ["investigate", "plan"]
    control["findings"].append(escape["id"])
    path.write_text(json.dumps(control))
    (repo.parents[1] / ".gitignore").write_text("ignored.py\n")
    (repo.parents[1] / "ignored.py").write_text("from pathlib import Path\nPath('ran').touch()")
    assert land() == ["plan"]
    reasons = []
    _, code = controls.review_rules("sample", _git("rev-parse", "HEAD"), reasons)
    assert code == 2 and "output" in reasons[0]
    assert not (repo.parents[1] / "ran").exists()


def test_report_checks_committed_evidence_and_scopes_findings(repo, monkeypatch):
    from seshat import ledger, verification

    flow.start("sample")
    _git("switch", "-q", "epic/sample")
    row = {
        "feature": "sample",
        "rule": "output",
        "kind": "policy",
        "evidence": "Mixed output.\n# heading",
        "correction": "Use one stream.",
        "occurrence": "a",
    }
    ledger.record(row)
    ledger.record(dict(row, feature="other", correction="Unrelated proposal."))
    _git("add", ".")
    _git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "policy")
    monkeypatch.setattr(verification, "measure", lambda *args: ({"dirty": False}, 0))
    report, code = flow.report("sample", "seshat")
    assert code == 1  # No task has landed.
    assert report["reasons"] == ["No task has landed yet."]
    assert [p["proposal"] for p in report["policy_questions"]] == ["Use one stream."]
    lines = "\n".join(flow._ledger_lines(report["rules"]))
    assert "Unrelated" not in lines
    assert r"\# heading" in lines


def test_next_preserves_independent_actions_on_ledger_error(repo, monkeypatch):
    flow.start("sample")
    missing = {"name": "old", "branch": "epic/gone", "tasks": []}
    features = [missing, *flow._features()]
    monkeypatch.setattr(flow, "_features", lambda: features)
    result = flow.next_actions()
    assert "epic/gone" in result["error"]
    assert [(a["feature"], a["action"]) for a in result["actions"]] == [("old", "plan"), ("sample", "plan")]


@pytest.mark.parametrize("path", ["../outside.py", "/private/checkout/test.py"])
def test_proof_errors_omit_local_paths(repo, path):
    from seshat import ledger

    folder = repo.parents[1] / "ledger/controls"
    folder.mkdir(parents=True)
    control = {
        "rule": "sample",
        "proof": path,
        "findings": list("abc"),
        "source": "spec.md",
        "target": "validator",
        "decision": "Reuse the validator.",
    }
    (folder / "sample.json").write_text(json.dumps(control))
    with pytest.raises(ValueError, match="Control sample") as error:
        ledger.controls()
    assert path not in str(error.value)
    assert str(repo.parents[1]) not in str(error.value)
