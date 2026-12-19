import os
import py_compile

import pytest

from seshat.runner import run_proof

PROOF = """import unittest
from check import valid

class Proof(unittest.TestCase):
    def test_rejects_bad(self):
        self.assertFalse(valid(-1), "private details")

    def test_accepts_good(self):
        self.assertTrue(valid(1), "private details")

    def test_unrelated(self):
        self.fail("Only run the two named examples")
"""


@pytest.fixture
def project(tmp_path):
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_check.py").write_text(PROOF)
    (tmp_path / "check.py").write_text("def valid(x): return x > 0")
    return tmp_path


def test_current_worktree_and_both_examples(project):
    check = project / "check.py"
    mtime = check.stat().st_mtime
    py_compile.compile(str(check), doraise=True)
    script = "tests/test_check.py"
    report, code = run_proof(project, script)
    assert code == 0
    assert report == {
        "passed": True,
        "examples": {"test_rejects_bad": "passed", "test_accepts_good": "passed"},
    }
    # The changed helper has the same size and timestamp as its cached version.
    check.write_text("def valid(x): return x < 0")
    os.utime(check, (mtime, mtime))
    report, code = run_proof(project, script)
    assert code == 1
    assert not report["passed"]
    assert report["examples"] == {"test_rejects_bad": "failed", "test_accepts_good": "failed"}
    assert "private" not in str(report)


@pytest.mark.parametrize(
    "broken",
    [
        PROOF.replace("test_accepts_good", "unused"),
        PROOF.replace("unittest.TestCase", "object"),
        PROOF.replace("self.assertFalse", 'self.skipTest("private")\n        self.assertFalse'),
        PROOF.replace("def test_accepts_good", "@unittest.expectedFailure\n    def test_accepts_good"),
        PROOF.replace("self.assertTrue", "return False\n        self.assertTrue"),
        PROOF.replace(
            "self.assertTrue",
            'with self.subTest(): self.skipTest("private")\n        self.assertFalse',
        ),
        'raise RuntimeError("private")',
        'print("private")\nraise SystemExit(0)',
    ],
)
def test_broken_examples(project, broken):
    script = "tests/test_check.py"
    (project / script).write_text(broken)
    report, code = run_proof(project, script)
    assert code == 2
    assert not report["passed"]
    assert report["error"] and "private" not in str(report)


def test_only_local_python_files(project):
    tests = project / "tests"
    (tests / "link.py").symlink_to(project / "check.py")
    for script in ("missing.py", "../check.py", str(project / "check.py"), "link.py", "test_check.pyc"):
        report, code = run_proof(tests, script)
        assert code == 2
        assert not report["passed"]
        assert "invalid proof file" in report["error"]
