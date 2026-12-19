import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from seshat import ledger
from seshat.repository import _git

BRIEF = {
    "feature": "sample",
    "rule": "clean-json",
    "occurrence": "output",
    "kind": "checkable",
    "source": "features/sample/spec.md",
    "evidence": "Progress text before JSON.",
    "correction": "Send progress to stderr.",
}
CONTROL = {
    "rule": "clean-json",
    "decision": "Reuse the validator.",
    "source": BRIEF["source"],
    "target": "tests/test_json.py::validator",
    "proof": "tests/test_json.py",
    "findings": ["one", "two", "three"],
}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    _git("init", "-q", "-b", "main")
    return tmp_path


def commit():
    _git("add", ".")
    _git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "ledger")
    return _git("rev-parse", "HEAD")


def test_parallel_records_and_dismissals(repo):
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(ledger.record, [BRIEF] * 4))
    assert len({r["id"] for r in rows}) == 4
    ledger.record(dict(BRIEF, occurrence="export", feature="other"))
    ledger.record(dict(BRIEF, occurrence="known", kind="covered"))
    ledger.record(dict(BRIEF, occurrence="later", kind="policy"))
    ledger.record(dict(BRIEF, occurrence="advice", kind="advisory"))
    for i, row in enumerate(rows):
        updated = ledger.dismiss(row["id"], "One shared issue")
        assert updated == dict(row, dismissed="One shared issue")
        summary = ledger.findings()["clean-json"]
        assert len(summary["findings"]) == 8
        assert summary["false_alarms"] == i + 1
        assert summary["count"] == (1 if i == 3 else 2)
    with pytest.raises(ValueError, match="already"):
        ledger.dismiss(rows[0]["id"], "Changed reason")


@pytest.mark.parametrize(
    "patch",
    [
        {"evidence": []},
        {"feature": "../other"},
        {"kind": "covered", "source": " "},
        {"occurrence": ""},
        {"rule": "outside/path"},
        {"kind": "unknown"},
        {"id": "overwrite"},
        {"dismissed": "forged"},
        {"private_log": "traceback"},
    ],
)
def test_reject_bad_brief_before_writing(repo, patch):
    with pytest.raises(ValueError):
        ledger.record(BRIEF | patch)
    assert not (repo / "ledger").exists()


def test_revision_read_is_independent_of_worktree(repo, monkeypatch):
    row = ledger.record(BRIEF)
    checks = repo / "ledger/controls"
    checks.mkdir()
    control = checks / "clean-json.json"
    control.write_text(json.dumps(CONTROL))
    revision = commit()
    monkeypatch.chdir(checks)
    control.write_text("{}")
    ledger.dismiss(row["id"], "A fixture warning")
    assert ledger.findings()["clean-json"]["count"] == 0
    with pytest.raises(ValueError, match="clean-json"):
        ledger.controls()
    assert ledger.findings(revision)["clean-json"]["count"] == 1
    assert ledger.controls(revision) == {"clean-json": CONTROL}


def test_reject_symlinks(repo):
    folder = repo / "ledger/findings"
    folder.mkdir(parents=True)
    (folder / "one.json").symlink_to(repo / "other")
    revision = commit()
    for ref in (None, revision):
        with pytest.raises(ValueError, match="regular"):
            ledger.findings(ref)
    with pytest.raises(ValueError):
        ledger.dismiss("one", "false")
    (repo / "ledger/controls").symlink_to(folder)
    with pytest.raises(ValueError):
        ledger.controls()


@pytest.mark.parametrize("payload", ["{", "[]", json.dumps(dict(BRIEF, id="other"))])
def test_corrupt_file(repo, payload):
    folder = Path("ledger/findings")
    folder.mkdir(parents=True)
    (folder / "one.json").write_text(payload)
    with pytest.raises(ValueError, match="one"):
        ledger.findings()


@pytest.mark.parametrize(
    "patch",
    [
        {"id": "not-linked"},
        {"rule": "other"},
        {"kind": "covered"},
        {"kind": "advisory"},
        {"kind": "policy"},
        {"occurrence": "one"},
        {"dismissed": "false"},
    ],
)
def test_invalid_evidence(patch):
    rows = [dict(BRIEF, id=k, occurrence=k) for k in CONTROL["findings"]]
    rows[-1].update(patch)
    with pytest.raises(ValueError, match="clean-json"):
        ledger.validate_control("clean-json", CONTROL, rows)


def test_control_repair_can_link_existing_coverage():
    rows = [dict(BRIEF, id=k, occurrence=k) for k in CONTROL["findings"]]
    rows.append(dict(BRIEF, id="four", occurrence="four", kind="covered"))
    repair = dict(CONTROL, findings=[*CONTROL["findings"], "four"])
    ledger.validate_control("clean-json", repair, rows)
    repair["findings"].append("one")
    with pytest.raises(ValueError, match="clean-json"):
        ledger.validate_control("clean-json", repair, rows)
