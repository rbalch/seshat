import json
import os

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


def test_handoff_order_and_cancellation(repo, monkeypatch):
    sample = {
        "name": "abc",
        "closed": False,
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
    missing = {"name": "old", "branch": "epic/gone", "tasks": [], "closed": False}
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


@pytest.fixture
def existing_control(repo, monkeypatch):
    """A finished feature with a control inherited from an earlier feature."""
    from seshat import ledger, verification

    flow.start("sample")
    _git("switch", "-q", "epic/sample")
    sha = _git("rev-parse", "HEAD")
    task = {"id": "A", "stage": "done", "commit": sha, "title": "Build", "owner": "b", "notes": []}
    feature = {**flow._open("sample"), "tasks": [task]}
    monkeypatch.setattr(flow, "_features", lambda name=None: [feature])
    checks = {"dirty": False, "revision": sha, "starting_revision": sha, "scenarios": {}}
    monkeypatch.setattr(verification, "measure", lambda *args: (checks, 0))
    finding = {
        "feature": "older",
        "rule": "positive",
        "kind": "checkable",
        "source": "rules.md",
        "evidence": "Accepted a negative value.",
        "correction": "Reject nonpositive values.",
    }
    ids = [ledger.record(dict(finding, occurrence=k))["id"] for k in "abc"]
    root = repo.parents[1]
    (root / "rules.md").write_text("Values must be positive.")
    proof = root / "test_positive.py"
    proof.write_text("""import unittest

def valid(value):
    return value > 0

class Proof(unittest.TestCase):
    def test_rejects_bad(self):
        self.assertFalse(valid(-1))

    def test_accepts_good(self):
        self.assertTrue(valid(1))
""")
    path = root / "ledger/controls/positive.json"
    path.parent.mkdir()
    control = {
        "rule": "positive",
        "source": "rules.md",
        "decision": "Reuse the validator.",
        "target": "test_positive.py::valid",
        "findings": ids,
        "proof": proof.name,
    }

    def commit():
        path.write_text(json.dumps(control))
        _git("add", ".")
        _git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "change")

    commit()
    return proof, control, commit


@pytest.mark.parametrize("failure, expected", [("assertion", 1), ("missing", 2), ("no evidence", 2)])
def test_report_checks_inherited_control_without_local_findings(existing_control, failure, expected):
    proof, _, commit = existing_control
    if failure == "assertion":
        proof.write_text(proof.read_text().replace("value > 0", "True"))
    elif failure == "missing":
        proof.unlink()
    else:
        for path in (proof.parent / "ledger/findings").glob("*.json"):
            path.unlink()
    commit()
    assert [a["action"] for a in flow.next_actions("sample")["actions"]] == ["report"]
    report, code = flow.report("sample", "seshat")
    assert not report["ready"] and code == expected
    assert "positive" in report["reasons"][0]
    rule = report["rules"]["positive"]
    assert not rule["proof"]["passed"]
    assert rule["findings"] == []
    text = flow.markdown(report)
    assert "positive" in text and "Accepted a negative value" not in text


@pytest.mark.parametrize(
    "feature, resolution", [("sample", "repair"), ("sample", "dismiss"), ("older", "repair")]
)
def test_investigation_blocks_report_even_when_proof_passes(existing_control, feature, resolution):
    from seshat import ledger

    proof, control, commit = existing_control
    report, code = flow.report("sample", "seshat")
    assert report["ready"] and code == 0
    escape = ledger.record(
        {
            "feature": feature,
            "rule": "positive",
            "kind": "covered",
            "source": proof.name,
            "occurrence": "fraction",
            "evidence": "The test missed a negative fraction.",
            "correction": "Check fractions too.",
        }
    )
    commit()
    actions = [a["action"] for a in flow.next_actions("sample")["actions"]]
    assert ("investigate" in actions) == (feature == "sample")
    report, code = flow.report("sample", "seshat")
    assert not report["ready"] and code == 1
    assert report["rules"]["positive"]["proof"]["passed"]
    assert "investigat" in report["reasons"][0].lower() and "positive" in report["reasons"][0]
    text = flow.markdown(report)
    assert "Work remains" in text
    assert (escape["evidence"] in text) == (feature == "sample")
    if resolution == "repair":
        proof.write_text(
            proof.read_text().replace("valid(-1))", "valid(-1))\n        self.assertFalse(valid(-0.5))")
        )
        control["findings"].append(escape["id"])
    else:
        ledger.dismiss(escape["id"], "The validator already rejects negative fractions.")
    commit()
    report, code = flow.report("sample", "seshat")
    assert report["ready"] and code == 0
    assert report["rules"]["positive"]["proof"]["passed"]


@pytest.mark.parametrize("filename", ["spec.md", "acceptance.py", "baseline.json", "result.md"])
@pytest.mark.parametrize("kind", ["empty", "link"])
def test_discovery_requires_regular_nonempty_files(repo, filename, kind):
    path = repo / filename
    path.unlink(missing_ok=True)
    if kind == "empty":
        path.touch()
    else:
        path.symlink_to("elsewhere")
    _git("add", ".")
    # Even matching object IDs must not make a link or an empty file valid.
    if filename in ("spec.md", "acceptance.py"):
        baseline = repo / "baseline.json"
        data = json.loads(baseline.read_text())
        data[path.stem + "_blob"] = _git("rev-parse", f":features/sample/{filename}")
        baseline.write_text(json.dumps(data))
    _git("add", ".")
    _git("-c", "user.name=Test", "-c", "user.email=a@example.invalid", "commit", "-qm", "change")
    _git("config", "seshat.base", "refs/heads/main")
    (row,) = flow.task_view()["discovery"]
    if filename == "result.md":
        assert row["status"] == "ready"
    else:
        assert row["status"] == "invalid" and filename in row["reason"]
        assert not flow.next_actions()["actions"]


@pytest.mark.parametrize("remote", ["team", "team/fork"])
def test_discovery_ignores_epic_result_and_uses_other_remotes(repo, monkeypatch, remote):
    _git("config", "seshat.base", "refs/heads/main")
    _git("switch", "-qc", "draft")
    (repo / "result.md").write_text("Not on the base")
    _git("add", ".")
    _git("-c", "user.name=Test", "-c", "user.email=a@example.invalid", "commit", "-qm", "draft")
    _git("remote", "add", remote, "offline")
    _git("update-ref", f"refs/remotes/{remote}/topic/epic/sample", "HEAD")
    assert flow.next_actions()["actions"][0]["action"] == "start"
    _git("update-ref", f"refs/remotes/{remote}/epic/sample", "HEAD")
    monkeypatch.chdir(repo)
    assert flow.next_actions("sample")["actions"] == [
        {"feature": "sample", "branch": "epic/sample", "action": "check_existing"}
    ]


@pytest.mark.skipif(os.name != "posix", reason="Requires byte filenames")
def test_unrelated_path_bytes_do_not_hide_a_start(repo):
    (repo / os.fsdecode(b"extra-\xff")).touch()
    _git("add", ".")
    _git("-c", "user.name=Test", "-c", "user.email=a@example.invalid", "commit", "-qm", "extra")
    _git("config", "seshat.base", "refs/heads/main")
    assert flow.task_view()["discovery"] == [{"name": "sample", "status": "ready"}]
    assert flow.next_actions()["actions"] == [
        {"feature": "sample", "branch": "epic/sample", "action": "start"}
    ]
