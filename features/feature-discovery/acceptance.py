"""Discover committed specs from a local Git remote without contacting GitHub."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

CLI = None
SUITE = """import unittest
from pathlib import Path

Path("suite-ran").touch()

class Acceptance(unittest.TestCase):
    def test_export(self):
        self.fail("Export has not shipped yet")
"""


class Project(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.remote = self.root / "upstream"
        self.repo = self.root / "clone"
        self.remote.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(
            HOME=directory.name,
            XDG_CONFIG_HOME=directory.name,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_TERMINAL_PROMPT="0",
            NO_COLOR="1",
            COLUMNS="80",
        )
        self.git("init", "-q", "-b", "develop", cwd=self.remote)
        self.git("config", "user.name", "Fixture", cwd=self.remote)
        self.git("config", "user.email", "fixture@example.invalid", cwd=self.remote)
        self.git("commit", "-qm", "initial", "--allow-empty", cwd=self.remote)
        self.spec("export")
        self.publish()
        self.git("clone", "-q", "--no-local", str(self.remote), str(self.repo), cwd=self.root)

    def git(self, *args, cwd=None):
        return subprocess.check_output(
            ["git", *args], cwd=cwd or self.repo, env=self.env, text=True, timeout=15
        ).strip()

    def spec(self, name):
        folder = self.remote / "features" / name
        folder.mkdir(parents=True)
        (folder / "spec.md").write_text(f"Implement {name}.\n")
        (folder / "acceptance.py").write_text(SUITE)
        baseline = {
            "revision": self.git("rev-parse", "HEAD", cwd=self.remote),
            "spec_blob": self.git("hash-object", "spec.md", cwd=folder),
            "acceptance_blob": self.git("hash-object", "acceptance.py", cwd=folder),
            "scenarios": {"test_export": "failed"},
        }
        (folder / "baseline.json").write_text(json.dumps(baseline))
        return folder

    def publish(self):
        self.git("add", "features", cwd=self.remote)
        self.git("commit", "-qm", "publish", cwd=self.remote)

    def complete(self):
        (self.remote / "features/export/result.md").write_text("Shipped export.\n")
        self.publish()
        self.git("fetch", "-q", "origin")

    def cli(self, cmd, *, cwd=None, data=None, code=0):
        run = subprocess.run(
            [CLI, *cmd.split()],
            text=True,
            input=json.dumps(data) if data else "",
            capture_output=True,
            cwd=cwd or self.repo,
            env=self.env,
            check=False,
            timeout=15,
        )
        message = f"{cmd}\n{run.stdout}{run.stderr}"
        if code is None:
            self.assertNotEqual(run.returncode, 0, message)
        else:
            self.assertEqual(run.returncode, code, message)
        if "--json" in cmd:
            try:
                return json.loads(run.stdout)
            except ValueError:
                self.fail(f"Expected JSON from {message}")
        return run.stdout

    def discoveries(self, command="tasks", cwd=None):
        rows = self.cli(command + " --json", cwd=cwd).get("discovery", [])
        return sorted((row.get("name"), row.get("status")) for row in rows)

    def actions(self, command="next", cwd=None):
        rows = self.cli(command + " --json", cwd=cwd)["actions"]
        return sorted((row["feature"], row["action"]) for row in rows)

    def track(self):
        self.git("branch", "custom/export")
        self.cli("feature create export --branch custom/export")
        self.cli(
            "task create --feature export --brief -",
            data={
                "id": "EX-1",
                "title": "Export orders",
                "goal": "Write CSV",
                "scope": "Orders only",
                "checks": ["Check headers"],
                "references": ["features/export/spec.md"],
                "depends_on": [],
            },
        )


class FixtureCheck(Project):
    def test_real_baseline_and_remote(self):
        self.assertEqual(self.git("symbolic-ref", "--short", "refs/remotes/origin/HEAD"), "origin/develop")
        result = self.cli("feature diff export --json", code=1)
        self.assertEqual(result["before"], {"test_export": "failed"})
        self.assertEqual(result["scenarios"], result["before"])
        self.assertTrue((self.repo / "suite-ran").exists())


class Acceptance(Project):
    def test_fresh_clone_shows_ready_work(self):
        self.assertEqual(self.cli("tasks --json")["features"], [])
        self.assertEqual(self.discoveries(), [("export", "ready")])
        text = self.cli("tasks").lower()
        self.assertIn("ready to implement", text)
        self.assertIn("export", text)
        self.assertEqual(self.discoveries("tasks --feature export"), [("export", "ready")])

    def test_next_can_start_by_name(self):
        self.assertEqual(self.actions(), [("export", "start")])
        self.assertEqual(self.actions("next --feature export"), [("export", "start")])
        text = self.cli("next").lower()
        self.assertIn("start", text)
        self.assertIn("export", text)

    def test_start_replaces_suggestion_with_plan(self):
        self.assertEqual(self.actions(), [("export", "start")])
        self.cli("feature start export")
        self.assertEqual(self.actions(), [("export", "plan")])
        self.assertEqual(self.discoveries(), [])
        rows = self.cli("tasks --json")["features"]
        self.assertEqual([(r["name"], r["tasks"]) for r in rows], [("export", [])])

    def test_mixed_dashboard(self):
        self.track()
        self.spec("invoices")
        self.publish()
        self.git("fetch", "-q", "origin")
        self.assertEqual(self.actions(), [("export", "claim"), ("invoices", "start")])
        self.assertEqual(self.discoveries(), [("invoices", "ready")])
        self.assertEqual(self.discoveries("tasks --feature export"), [])
        text = self.cli("tasks")
        self.assertIn("EX-1", text)
        self.assertIn("invoices", text)

    def test_wait_for_fetch_and_ignore_worktree(self):
        self.spec("import-orders")
        self.publish()
        other = self.root / "builder"
        self.git("worktree", "add", "-q", "-b", "spec/draft", str(other))
        (other / "features/export/result.md").write_text("Only in a builder checkout.")
        self.git("add", ".", cwd=other)
        self.git(
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "commit",
            "-qm",
            "draft",
            cwd=other,
        )
        self.assertEqual(self.discoveries(cwd=other), [("export", "ready")])
        self.git("fetch", "-q", "origin")
        for tree in (self.repo, other):
            self.assertEqual(self.discoveries(cwd=tree), [("export", "ready"), ("import-orders", "ready")])

    def test_explicit_base(self):
        self.complete()
        self.git("config", "seshat.base", "refs/heads/develop")
        self.assertEqual(self.actions(), [("export", "start")])
        self.git("config", "seshat.base", "refs/remotes/origin/develop")
        self.assertEqual(self.actions(), [])

    def test_no_base_does_not_assume_approval(self):
        self.git("remote", "remove", "origin")
        self.assertEqual(self.discoveries(), [])
        self.assertEqual(self.actions(), [])
        self.track()
        self.assertEqual(self.actions(), [("export", "claim")])

    def test_bad_base_keeps_local_actions(self):
        self.track()
        self.git("config", "seshat.base", "refs/heads/missing")
        for command in ("tasks --json", "next --json"):
            data = self.cli(command, code=None)
            self.assertIn("missing", data.get("error", ""))
            self.assertIn("EX-1", str(data))

    def test_local_epic_needs_inspection(self):
        self.git("branch", "epic/export")
        self.assertEqual(self.actions(), [("export", "check_existing")])
        self.assertEqual(self.discoveries(), [("export", "check_existing")])
        self.assertIn("check existing work", self.cli("tasks").lower())

    def test_fetched_epic_needs_inspection(self):
        self.git("branch", "epic/export", cwd=self.remote)
        self.git("fetch", "-q", "origin")
        self.assertEqual(self.git("branch", "--list", "epic/export"), "")
        self.assertEqual(self.actions("next --feature export"), [("export", "check_existing")])
        self.assertEqual(self.discoveries(), [("export", "check_existing")])

    def test_completed_history(self):
        self.git("branch", "epic/export")
        self.complete()
        self.assertEqual(self.discoveries(), [])
        self.assertEqual(self.actions(), [])
        self.assertNotIn("export", self.cli("tasks"))
        for command in ("tasks --all", "tasks --feature export"):
            self.assertEqual(self.discoveries(command), [("export", "complete")])
            self.assertIn("complete", self.cli(command).lower())

    def test_unfinished_work_after_result(self):
        self.track()
        self.complete()
        self.assertEqual(self.discoveries(), [("export", "conflict")])
        self.assertIn("EX-1", self.cli("tasks"))
        self.assertIn(("export", "claim"), self.actions())
        self.assertNotIn(("export", "start"), self.actions())

    def test_registered_work_stays_visible(self):
        self.track()
        self.assertEqual(self.discoveries(), [])
        self.assertEqual(self.actions(), [("export", "claim")])
        self.assertIn("EX-1", self.cli("tasks"))
        self.cli("task cancel EX-1 --reason withdrawn")
        self.cli("feature close export")
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.discoveries(), [])
        self.assertTrue(self.cli("tasks --feature export --json")["features"][0]["closed"])

    def test_all_includes_closed_records(self):
        self.track()
        self.cli("task cancel EX-1 --reason withdrawn")
        self.cli("feature close export")
        rows = self.cli("tasks --all --json")["features"]
        self.assertEqual([(r["name"], r["closed"]) for r in rows], [("export", True)])

    def test_invalid_specs_do_not_hide_valid_work(self):
        (self.spec("drift") / "acceptance.py").write_text("Changed after agreement.")
        (self.spec("incomplete") / "baseline.json").unlink()
        (self.spec("broken") / "baseline.json").write_text("{")
        self.publish()
        self.git("fetch", "-q", "origin")
        self.assertEqual(
            self.discoveries(),
            [
                ("broken", "invalid"),
                ("drift", "invalid"),
                ("export", "ready"),
                ("incomplete", "invalid"),
            ],
        )
        for row in self.cli("tasks --json")["discovery"]:
            if row["status"] == "invalid":
                self.assertTrue(row.get("reason"))
        self.assertEqual([name for name, action in self.actions() if action == "start"], ["export"])

    def test_views_leave_clone_untouched(self):
        self.remote.rename(self.root / "offline")
        refs = self.git("show-ref")
        for command in ("tasks", "tasks --json", "next", "next --json"):
            self.cli(command)
        self.assertEqual(self.git("show-ref"), refs)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertFalse((self.repo / "suite-ran").exists())
        self.assertFalse((self.repo / ".git/seshat").exists())
