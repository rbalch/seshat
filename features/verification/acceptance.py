"""Run directly with an absolute or relative Seshat executable as the argument."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI = None
SUITE = """
import unittest
from pathlib import Path
class Acceptance(unittest.TestCase):
    def test_a(self):
        print("incidental")
        self.assertTrue(Path("a").exists(), "missing a")
    def test_b(self):
        if not Path("b").exists():
            self.skipTest("waiting for b")
    def test_c(self):
        self.assertTrue(Path("c").exists(), "missing c")
"""


class Acceptance(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = self.root / "features" / "sample"
        self.project.mkdir(parents=True)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=str(self.root), GIT_CONFIG_NOSYSTEM="1", NO_COLOR="1", COLUMNS="64")
        for args in [
            ["init", "-q"],
            [
                "-c",
                "user.name=Test",
                "-c",
                "user.email=t@example.invalid",
                "commit",
                "-qm",
                "start",
                "--allow-empty",
            ],
        ]:
            subprocess.run(["git", *args], cwd=self.root, env=self.env, check=True)
        self.script = self.project / "acceptance.py"
        self.script.write_text(SUITE)
        self.spec = self.project / "spec.md"
        self.spec.write_text("Check sample")
        self.saved = self.project / "baseline.json"
        (self.root / "c").touch()

    def invoke(self, action, code, name="sample", *, plain=False):
        cmd = [CLI, "feature", action, name]
        if not plain:
            cmd.append("--json")
        result = subprocess.run(
            cmd, cwd=self.project, capture_output=True, text=True, env=self.env, timeout=20
        )
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        self.assertNotIn("\x1b", result.stdout)
        if plain:
            return result.stdout
        self.assertTrue(result.stdout.strip(), result.stderr)
        data = json.loads(result.stdout)
        if "error" in data:
            self.assertEqual(code, 2)
        return data

    def test_reports(self):
        report = self.invoke("verify", 1)
        self.assertEqual(report["counts"], {"passed": 1, "failed": 1, "blocked": 1})
        self.assertIn("missing a", report["evidence"]["test_a"])
        self.assertIn("waiting for b", report["evidence"]["test_b"])
        text = self.invoke("verify", 1, plain=True)
        for label in ("test_a", "test_b", "test_c", "missing a", "waiting for b"):
            self.assertIn(label, text)

    def test_baseline(self):
        self.invoke("baseline", 0)
        before = self.saved.read_bytes()
        self.assertEqual(json.loads(before)["scenarios"]["test_b"], "blocked")
        self.assertIn("error", self.invoke("baseline", 2))
        self.assertEqual(before, self.saved.read_bytes())

    def test_diff(self):
        self.invoke("baseline", 0)
        before = self.saved.read_bytes()
        (self.root / "a").touch()
        (self.root / "c").unlink()
        report = self.invoke("diff", 1)
        self.assertEqual(report["improved"], ["test_a"])
        self.assertEqual(report["regressed"], ["test_c"])
        self.assertEqual(report["before"]["test_b"], "blocked")
        for filename in ("b", "c"):
            (self.root / filename).touch()
        self.assertEqual(self.invoke("diff", 0)["counts"]["passed"], 3)
        self.assertEqual(before, self.saved.read_bytes())

    def test_drift(self):
        self.invoke("baseline", 0)
        for path in (self.spec, self.script):
            old = path.read_text()
            path.write_text(old + "\n")
            self.assertIn("error", self.invoke("diff", 2))
            path.write_text(old)
        data = json.loads(self.saved.read_text())
        del data["scenarios"]["test_a"]
        self.saved.write_text(json.dumps(data))
        self.assertIn("error", self.invoke("diff", 2))

    def test_incomplete(self):
        self.script.unlink()
        self.assertIn("error", self.invoke("baseline", 2))
        for script in (
            "import unittest\nclass Acceptance(unittest.TestCase): pass",
            SUITE + "\nclass FixtureCheck(unittest.TestCase):\n    def test_bad(self): self.fail()",
        ):
            self.script.write_text(script)
            self.assertIn("error", self.invoke("baseline", 2))
            self.assertFalse(self.saved.exists())

    def test_blocked(self):
        (self.root / "a").touch()
        report = self.invoke("verify", 2)
        self.assertEqual(report["scenarios"]["test_b"], "blocked")
        self.assertIn("error", self.invoke("verify", 2, "../sample"))


if __name__ == "__main__":
    CLI = str(Path(sys.argv.pop(1)).absolute())
    unittest.main(verbosity=2)
