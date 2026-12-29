"""Run the project tool against real feature comparisons in disposable repos."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

CLI = None
TOOL = "check-earlier-suites"


class Acceptance(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.env = dict(os.environ, PATH=str(Path(CLI).parent) + os.pathsep + os.environ["PATH"])
        self.call("git", "init", "-q")
        self.call(
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "--allow-empty",
            "-qm",
            "start",
        )
        folder = Path(".seshat/tools") / TOOL
        if folder.exists():
            shutil.copytree(folder, self.root / folder)
        self.suite("current", "self.fail()")
        self.suite("alpha", "pass")
        self.suite("beta", "pass")
        (self.root / "features/draft").mkdir()

    def call(self, *args, check=True):
        return subprocess.run(
            args, cwd=self.root, env=self.env, check=check, capture_output=True, text=True, timeout=30
        )

    def suite(self, name, *checks):
        folder = self.root / "features" / name
        folder.mkdir(parents=True)
        (folder / "spec.md").write_text(name)
        (folder / "result.md").write_text(name)
        code = "import unittest\nfrom pathlib import Path\nclass Acceptance(unittest.TestCase):\n"
        for i, check in enumerate(checks):
            code += f"    def test_case_{i}(self):\n"
            code += f"        with Path('runs').open('a') as log: print('{name}', file=log)\n"
            code += f"        {check}\n"
        (folder / "acceptance.py").write_text(code)
        self.call(CLI, "feature", "baseline", name, "--json")
        (self.root / "runs").unlink()

    def invoke(self, *names):
        return self.call(CLI, "tool", "run", TOOL, "--", *names, check=False)

    def test_completed_only(self):
        run = self.invoke("current")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual((self.root / "runs").read_text().splitlines(), ["alpha", "beta"])
        self.assertIn("Total  2 suites  2 passed  0 failed  0 blocked  0 errors", run.stdout)

    def test_explicit_subset(self):
        run = self.invoke("current", "beta")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual((self.root / "runs").read_text().splitlines(), ["beta"])
        self.assertIn("beta  1 passed  0 failed  0 blocked", run.stdout)

    def test_invalid_selection_runs_nothing(self):
        self.assertEqual(self.call(CLI, "tool", "show", TOOL, check=False).returncode, 0)
        for args in [
            (),
            ("missing",),
            ("current", "alpha", "alpha"),
            ("current", "alpha", "current"),
            ("current", "../beta"),
            ("current", "draft"),
            ("current", "alpha", "missing"),
        ]:
            with self.subTest(args=args):
                self.assertNotEqual(self.invoke(*args).returncode, 0)
                self.assertFalse((self.root / "runs").exists())
        for name in ("alpha", "beta"):
            (self.root / "features" / name / "result.md").unlink()
        self.assertNotEqual(self.invoke("current").returncode, 0)

    def test_unmet_checks(self):
        self.suite("bad", "self.fail()", "self.skipTest('offline')")
        run = self.invoke("current")
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("bad  0 passed  1 failed  1 blocked", run.stdout)
        self.assertIn("test_case_0", run.stdout)
        self.assertIn("test_case_1", run.stdout)
        self.assertIn("Total  3 suites  2 passed  1 failed  1 blocked  0 errors", run.stdout)
        self.assertNotEqual(self.invoke("current", "bad").returncode, 0)

    def test_blocked_alone_fails(self):
        self.suite("offline", "self.skipTest('offline')")
        run = self.invoke("current", "offline")
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("offline  0 passed  0 failed  1 blocked", run.stdout)

    def test_broken_comparison_continues(self):
        (self.root / "features/alpha/spec.md").write_text("changed")
        run = self.invoke("current")
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("alpha", run.stderr)
        self.assertIn("beta  1 passed", run.stdout)
        self.assertIn("Total  2 suites  1 passed  0 failed  0 blocked  1 error", run.stdout)
