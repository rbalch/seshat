"""Public CLI scenarios in a disposable repository."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

CLI = None


class Acceptance(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=temp.name, GIT_CONFIG_NOSYSTEM="1", NO_COLOR="1")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "test@example.invalid")
        self.git("commit", "-qm", "start", "--allow-empty")
        self.cli("feature draft demo")
        self.folder = self.root / "features" / "demo"
        (self.folder / "acceptance.py").write_text("""from pathlib import Path
import unittest
class Acceptance(unittest.TestCase):
    def test_result(self):
        self.assertTrue(Path('result').exists())
""")
        self.cli("feature baseline demo")
        self.git("add", ".")
        self.git("commit", "-qm", "spec")

    def git(self, *args):
        return subprocess.check_output(["git", *args], text=True, env=self.env, cwd=self.root).strip()

    def cli(self, cmd, code=0, data=None, structured=False):
        args = [CLI, *cmd.split()]
        if structured:
            args.append("--json")
        run = subprocess.run(
            args,
            input=json.dumps(data) if data else "",
            capture_output=True,
            text=True,
            cwd=self.root,
            env=self.env,
            timeout=20,
        )
        self.assertEqual(run.returncode, code, run.stderr + run.stdout)
        if structured:
            self.assertTrue(run.stdout.strip(), run.stderr)
            return json.loads(run.stdout)
        return run.stdout

    def task(self, key, *deps):
        self.cli(
            "task create --feature demo --brief -",
            data=dict(
                id=key,
                title=key,
                goal="Deliver result",
                scope="one file",
                checks=["test"],
                references=["spec.md"],
                depends_on=deps,
            ),
        )

    def start(self):
        start = self.cli("feature start demo", structured=True)
        self.assertEqual(start["branch"], "epic/demo")
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.git("switch", "-q", "epic/demo")

    def actions(self):
        entries = self.cli("next --feature demo", structured=True)["actions"]
        return [(row.get("id"), row["action"]) for row in entries]

    def test_resume(self):
        self.start()
        self.assertEqual(self.actions(), [(None, "plan")])
        self.task("D1")
        self.cli("task claim D1 --owner builder")
        self.git("commit", "-qm", "progress", "--allow-empty")
        head = self.git("rev-parse", "HEAD")
        self.cli("feature start demo")
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(self.actions(), [("D1", "continue")])
        self.assertIn("builder", self.cli("next"))

    def test_guardrails(self):
        self.assertIn("error", self.cli("feature start missing", 2, structured=True))
        self.git("branch", "epic/demo")
        self.assertIn("epic/demo", self.cli("feature start demo", 2, structured=True)["error"])
        self.assertEqual(self.cli("tasks", structured=True)["features"], [])

    def test_priorities(self):
        self.start()
        self.task("D1")
        self.task("D2", "D1")
        self.task("D3")
        self.cli("task claim D1 --owner builder")
        self.cli("task submit D1")
        self.assertEqual(self.actions(), [("D1", "review"), ("D3", "claim"), ("D2", "blocked")])
        self.cli("task approve D1 --reviewer reviewer")
        self.assertEqual(self.actions()[0], ("D1", "integrate"))
        self.cli("task cancel D1 --reason changed")
        self.assertIn(("D2", "replan"), self.actions())
        self.assertEqual(self.actions(), self.actions())

    def test_report(self):
        self.start()
        self.task("D1")
        (self.root / "result").touch()
        self.git("add", "result")
        self.git("commit", "-qm", "result")
        self.assertFalse(self.cli("feature report demo", 1, structured=True)["ready"])
        self.cli("task claim D1 --owner builder")
        self.cli("task submit D1")
        self.cli("task reject D1 --reviewer r --reason missing-docs")
        self.cli("task submit D1")
        self.cli("task approve D1 --reviewer r")
        sha = self.git("rev-parse", "HEAD")
        self.cli("task integrate D1 --commit " + sha)
        self.assertEqual(self.actions(), [(None, "report")])
        report = self.cli("feature report demo", structured=True)
        self.assertTrue(report["ready"])
        self.assertIn("test_result", report["verification"]["improved"])
        self.assertIn("missing-docs", self.cli("feature report demo"))
        self.assertIn(sha, json.dumps(report["tasks"]))
        (self.root / "result").unlink()
        self.assertFalse(self.cli("feature report demo", 1, structured=True)["ready"])
        self.git("switch", "-q", "main")
        self.assertIn("error", self.cli("feature report demo", 2, structured=True))
