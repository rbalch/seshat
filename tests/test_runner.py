from pathlib import Path

import pytest

from seshat.runner import run_suite


def run(tmp_path, body):
    script = tmp_path / "acceptance.py"
    script.write_text("import unittest\nclass Acceptance(unittest.TestCase):\n" + body)
    return run_suite(tmp_path, script, Path("/test/cli"), timeout=3)


def test_runner(tmp_path):
    result = run(
        tmp_path,
        """
    def test_ok(self):
        self.assertEqual(CLI, "/test/cli")
        print("noise")
    def test_blocked(self):
        self.skipTest("needs a file")
    def test_fail(self):
        with self.subTest():
            self.fail("missing")
""",
    )
    assert result["scenarios"] == {"test_ok": "passed", "test_blocked": "blocked", "test_fail": "failed"}
    assert "missing" in result["evidence"]["test_fail"]


@pytest.mark.parametrize(
    "body",
    [
        "    pass",
        "    def test_one(self): pass\n    @classmethod\n    def setUpClass(cls): raise RuntimeError()",
        "    def test_foo(self):pass\n    @classmethod\n    def tearDownClass(cls): raise RuntimeError()",
    ],
)
def test_incomplete(tmp_path, body):
    with pytest.raises(ValueError, match="runner failed"):
        run(tmp_path, body)


def test_setup_error_is_not_an_assertion_failure(tmp_path):
    with pytest.raises(ValueError, match="broken setup"):
        run(tmp_path, "    def setUp(self): raise RuntimeError('broken setup')\n    def test_ok(self): pass")
