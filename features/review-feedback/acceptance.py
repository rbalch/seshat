"""Run the public CLI against disposable repositories. No GitHub access needed."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

CLI = None
PR = "https://github.com/example/project/pull/33"
OTHER = "https://github.com/example/project/pull/34"


class Project(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "project"
        self.root.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=directory.name, GIT_CONFIG_NOSYSTEM="1", NO_COLOR="1")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        feature = self.root / "features/demo"
        feature.mkdir(parents=True)
        (feature / "spec.md").write_text("Create a result file.\n")
        (feature / "acceptance.py").write_text("""from pathlib import Path
import unittest

class Acceptance(unittest.TestCase):
    def test_result(self):
        self.assertTrue(Path("result").is_file())
""")
        self.commit("agreement")
        self.cli("feature baseline demo")
        self.spec = self.commit("baseline")
        self.cli("feature start demo")
        self.git("switch", "-q", "epic/demo")
        self.task("D1")
        self.head = self.land("D1")

    def git(self, *args):
        return subprocess.check_output(
            ["git", *args], cwd=self.root, env=self.env, text=True, timeout=15
        ).strip()

    def commit(self, message):
        self.git("add", ".")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def cli(self, command, *, data=None, cwd=None, reject=False):
        run = subprocess.run(
            [CLI, *command.split()],
            cwd=cwd or self.root,
            env=self.env,
            text=True,
            input=json.dumps(data) if data else "",
            capture_output=True,
            check=False,
            timeout=20,
        )
        detail = f"{command}\n{run.stderr}{run.stdout}"
        if reject:
            self.assertNotEqual(run.returncode, 0, detail)
            self.assertTrue((run.stdout + run.stderr).strip(), detail)
        else:
            self.assertEqual(run.returncode, 0, detail)
        if "--json" in command:
            try:
                return json.loads(run.stdout)
            except ValueError:
                self.fail(f"Missing JSON response for {detail}")
        return run.stdout

    def task(self, key):
        self.cli(
            "task create --feature demo --brief -",
            data={
                "id": key,
                "title": "Create result" if key == "D1" else "Include totals",
                "scope": "Result file",
                "goal": "Write the requested result",
                "checks": ["Check result contents"],
                "references": ["features/demo/spec.md" if key == "D1" else PR + "#issuecomment-1"],
                "depends_on": [] if key == "D1" else ["D1"],
            },
        )

    def land(self, key):
        self.cli(f"task claim {key} --owner builder")
        (self.root / "result").write_text(key)
        self.cli(f"task submit {key}")
        self.cli(f"task approve {key} --reviewer audit")
        sha = self.commit(key)
        self.cli(f"task integrate {key} --commit {sha}")
        return sha

    def feature(self, cwd=None):
        rows = self.cli("tasks --feature demo --json", cwd=cwd)["features"]
        self.assertEqual(len(rows), 1)
        return rows[0]

    def actions(self, cwd=None):
        return self.cli("next --feature demo --json", cwd=cwd)["actions"]

    def review(self, sha=None, pr=PR, reject=False):
        self.cli(f"feature review demo --pr {pr} --commit {sha or self.head}", reject=reject)

    def waiting(self, cwd=None):
        feature = self.feature(cwd)
        self.assertFalse(feature["closed"])
        self.assertEqual(feature.get("pr"), PR)
        self.assertEqual(feature.get("review_commit"), self.git("rev-parse", "epic/demo"))
        self.assertIs(feature.get("awaiting_review"), True)
        rows = self.actions(cwd)
        self.assertEqual([(r["action"], r.get("pr")) for r in rows], [("await_review", PR)])


class FixtureCheck(Project):
    def test_ready_for_first_review(self):
        self.assertEqual(self.actions()[0]["action"], "report")
        self.assertTrue(self.cli("feature report demo --json")["ready"])


class Acceptance(Project):
    def test_report_alone_leaves_feature_open(self):
        before = self.feature()
        self.assertTrue(self.cli("feature report demo --json")["ready"])
        self.assertEqual(self.feature(), before)
        self.assertFalse(before["closed"])
        self.assertEqual([a["action"] for a in self.actions()], ["report"])

    def test_review_visible_in_another_worktree(self):
        self.review()
        self.review()
        other = self.root.parent / "other"
        self.git("worktree", "add", "-q", str(other), "main")
        self.waiting(other)
        text = self.cli("tasks", cwd=other)
        self.assertIn("awaiting review", text.lower())
        self.assertIn("33", text)
        self.assertIn("33", self.cli("next", cwd=other))
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_reject_wrong_pr_and_stale_head(self):
        self.review()
        before = self.feature()
        self.review(pr=OTHER, reject=True)
        self.review(sha=self.spec, reject=True)
        self.assertEqual(self.feature(), before)
        self.waiting()

    def test_follow_up_preserves_original_work(self):
        original = self.cli("task show D1 --json")
        self.review()
        self.task("D2")
        self.assertEqual(self.feature().get("pr"), PR)
        self.assertIs(self.feature().get("awaiting_review"), False)
        self.assertEqual([(a.get("id"), a["action"]) for a in self.actions()], [("D2", "claim")])
        self.review(reject=True)
        self.cli(f"feature close demo --merged-pr {PR}", reject=True)
        self.assertIs(self.cli("feature report demo --json", reject=True).get("ready"), False)
        fixed = self.land("D2")
        self.assertEqual(self.cli("task show D1 --json"), original)
        self.assertEqual([a["action"] for a in self.actions()], ["report"])
        report = self.cli("feature report demo --json")
        self.assertTrue(report["ready"])
        self.assertEqual({t["id"] for t in report["tasks"]}, {"D1", "D2"})
        self.assertIn(PR + "#issuecomment-1", str(report["tasks"]))
        self.assertEqual(report["verification"]["improved"], ["test_result"])
        self.assertEqual(self.git("diff", self.spec, "--", "features/demo"), "")
        self.review(sha=fixed)
        self.waiting()

    def test_changed_tip_requires_new_handoff(self):
        self.review()
        (self.root / "notes").write_text("Revised wording")
        head = self.commit("review edit")
        self.assertIs(self.feature().get("awaiting_review"), False)
        self.assertEqual([a["action"] for a in self.actions()], ["report"])
        self.review(reject=True)
        self.cli(f"feature close demo --merged-pr {PR}", reject=True)
        self.review(sha=head)
        self.waiting()

    def test_wait_keeps_independent_actions(self):
        self.git("branch", "epic/other", "main")
        self.cli("feature create other --branch epic/other")
        self.review()
        rows = self.cli("next --json")["actions"]
        self.assertCountEqual(
            [(row["feature"], row["action"]) for row in rows],
            [("demo", "await_review"), ("other", "plan")],
        )

    def test_close_after_matching_merge_only(self):
        self.review()
        self.cli("feature close demo", reject=True)
        self.cli(f"feature close demo --merged-pr {OTHER}", reject=True)
        self.waiting()
        self.cli(f"feature close demo --merged-pr {PR}")
        self.assertEqual(self.cli("tasks --json")["features"], [])
        self.cli("feature reopen demo", reject=True)
        closed = self.feature()
        self.assertTrue(closed["closed"])
        self.assertEqual(closed.get("pr"), PR)
        self.assertEqual(closed["tasks"][0]["commit"], self.head)

    def test_recover_early_close(self):
        before = self.feature()
        self.cli("feature close demo")
        self.git("switch", "-q", "main")
        self.cli("feature reopen demo")
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertEqual(self.feature(), before)
        self.assertEqual(self.git("rev-parse", "epic/demo"), self.head)
        self.task("D2")
        self.assertEqual(self.actions()[0].get("id"), "D2")
        self.git("switch", "-q", "epic/demo")
        self.assertTrue(self.land("D2"))
        self.assertTrue(self.cli("feature report demo --json")["ready"])

    def test_reopen_requires_original_branch(self):
        self.cli("feature close demo")
        self.git("switch", "-q", "main")
        self.git("branch", "-m", "epic/demo", "archived")
        self.cli("feature reopen demo", reject=True)
        self.assertTrue(self.feature()["closed"])
        self.assertEqual(self.git("branch", "--list", "epic/demo"), "")
        self.git("branch", "-m", "archived", "epic/demo")
        self.cli("feature reopen demo")
        self.assertFalse(self.feature()["closed"])
