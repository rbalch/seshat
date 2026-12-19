import json
from pathlib import Path

import pytest

from seshat import verification as v


@pytest.fixture
def suite(tmp_path, monkeypatch):
    folder = tmp_path / "features" / "demo"
    folder.mkdir(parents=True)
    monkeypatch.setattr(v, "feature_path", lambda name: folder)
    monkeypatch.setattr(v, "_git", lambda *args: "a" * 40)
    for file in ["spec.md", "acceptance.py"]:
        (folder / file).write_text("sample")

    def check(action, states):
        monkeypatch.setattr(
            v, "run_suite", lambda *args: {"scenarios": states, "evidence": {"test_a": "private"}}
        )
        return v.measure(action, "demo", Path("seshat"))

    return check, folder / "baseline.json"


def test_comparison_by_id(suite):
    check, path = suite
    assert check("baseline", {"a": "failed", "b": "passed"})[1] == 0
    assert "private" not in path.read_text()
    report, code = check("diff", {"b": "blocked", "a": "passed"})
    assert code == 2 and report["regressed"] == ["b"] and report["improved"] == ["a"]
    with pytest.raises(FileExistsError):
        v._save(path, {"new": "write"})


@pytest.mark.parametrize("value", [None, [], {}, {"revision": "b" * 40, "scenarios": {}}])
def test_corrupt_baseline(suite, value):
    check, path = suite
    path.write_text(json.dumps(value))
    with pytest.raises(ValueError):
        check("diff", {"a": "passed"})


@pytest.mark.parametrize("change", [{"revision": 10**39}, {"scenarios": {}}, {"scenarios": {"a": "unknown"}}])
def test_invalid_fields(suite, change):
    check, path = suite
    check("baseline", {"a": "failed"})
    path.write_text(json.dumps(json.loads(path.read_text()) | change))
    with pytest.raises(ValueError):
        check("diff", {"a": "passed"})


def test_json_parser_error(monkeypatch, capsys):
    from seshat.cli import main

    monkeypatch.setattr("sys.argv", ["seshat", "feature", "verify", "--json"])
    with pytest.raises(SystemExit) as result:
        main()
    assert result.value.code == 2
    assert "error" in json.loads(capsys.readouterr().out)
