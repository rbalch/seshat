"""Black-box checks for features/tasks/spec.md. Run with python3 acceptance.py [CLI]."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier


CLI = None
FEATURE = "rust-support"
EPIC = "epic/rust-support"
SPEC = Path(__file__).with_name("spec.md")
SAMPLE = json.loads(SPEC.read_text().split("```json")[1].split("```")[0])


def brief(task_id, *deps):
    if task_id == "RS-02":
        return dict(SAMPLE, depends_on=list(deps))
    return dict(SAMPLE, id=task_id, title="Manifest " + task_id, depends_on=list(deps),
                goal="Generate a Cargo manifest.", scope="Write Cargo.toml.",
                checks=["Check the package name."])


def snapshot(data):
    """Keep assumptions about the proposed dashboard JSON layout here."""
    return {
        f["name"]: {t["id"]: t for t in f["tasks"]}
        for f in data["features"]
    }


def stage(task):
    return task["stage"].lower().replace("_", " ")


class Sandbox(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / "project"
        self.repo.mkdir()
        self.left = self.root / "builder-a"
        self.right = self.root / "builder-b"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=str(self.root), XDG_CONFIG_HOME=str(self.root / "config"),
                        GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0", NO_COLOR="1",
                        COLUMNS="80", TERM="dumb")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "user.name", "Seshat fixture")
        self.git("commit", "-qm", "start", "--allow-empty")
        self.git("branch", EPIC)
        self.git("branch", "epic/docs")
        for path in (self.left, self.right):
            self.git("worktree", "add", "-q", "-b", path.name, str(path))
        self.git("commit", "-qm", "builder work", "--allow-empty", cwd=self.left)
        self.sha = self.git("rev-parse", "HEAD", cwd=self.left)

    def git(self, *args, cwd=None):
        return subprocess.check_output(["git", *args], env=self.env, cwd=cwd or self.repo,
                                       text=True, timeout=15).strip()

    def land(self):
        self.git("switch", "-q", EPIC)
        self.git("merge", "--ff-only", self.sha)


class FixtureCheck(Sandbox):
    def test_worktrees_and_ancestry(self):
        common = {self.git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=p)
                  for p in (self.repo, self.left, self.right)}
        self.assertEqual(len(common), 1)
        self.assertNotIn(self.sha, self.git("rev-list", EPIC))
        self.land()
        self.assertIn(self.sha, self.git("rev-list", EPIC))
        self.assertEqual(SAMPLE["depends_on"], ["RS-01"])


class Acceptance(Sandbox):
    def invoke(self, *args, cwd=None, stdin=None):
        return subprocess.run([CLI, *args], input=stdin if stdin is not None else "",
                              capture_output=True, text=True, cwd=cwd or self.repo,
                              env=self.env, timeout=15)

    def ok(self, *args, **kw):
        result = self.invoke(*args, **kw)
        self.assertEqual(result.returncode, 0, (args, result.stderr, result.stdout))
        return result.stdout

    def board(self, *args, cwd=None):
        return json.loads(self.ok("tasks", *args, "--json", cwd=cwd))

    def rejected(self, *args, **kw):
        before = self.board()
        result = self.invoke(*args, **kw)
        self.assertNotEqual(result.returncode, 0, args)
        self.assertTrue(result.stderr.strip(), args)
        self.assertEqual(self.board(), before)

    def create(self, task_id, *deps, feature=FEATURE):
        self.ok("task", "create", "--feature", feature, "--brief", "-",
                stdin=json.dumps(brief(task_id, *deps)))

    def plan(self):
        self.ok("feature", "create", FEATURE, "--branch", EPIC)
        self.ok("feature", "create", "docs", "--branch", "epic/docs")
        self.create("RS-01")
        self.create("RS-02", "RS-01")
        self.create("D-01", feature="docs")

    def check(self, task_id, expected, owner=None, blocker=None, cwd=None):
        task = snapshot(self.board(cwd=cwd))[FEATURE][task_id]
        self.assertEqual(stage(task), expected)
        text = self.ok("tasks", cwd=cwd)
        self.assertNotIn("\x1b", text)
        self.assertTrue(all(len(line) <= 80 for line in text.splitlines()), text)
        row = next(line for line in text.splitlines() if task_id in line and expected in line.lower())
        if owner:
            self.assertEqual(task["owner"], owner)
            self.assertIn(owner, row)
        if blocker:
            self.assertIn(blocker, json.dumps(task))
            self.assertIn(blocker, row)
        return task

    def claim(self):
        self.ok("task", "claim", "RS-01", "--owner", "b1")

    def approve(self):
        self.ok("task", "submit", "RS-01")
        self.ok("task", "approve", "RS-01", "--reviewer", "r1")

    def test_1_visibility(self):
        self.assertEqual(self.board(), {"features": []})
        self.assertTrue(self.ok("tasks").strip())
        self.plan()
        expected = self.board()
        self.assertEqual([f["name"] for f in expected["features"]], ["docs", FEATURE])
        self.assertEqual(list(snapshot(expected)[FEATURE]), ["RS-01", "RS-02"])
        for path in (self.left, self.right):
            self.assertEqual(self.board(cwd=path), expected)
            self.check("RS-01", "ready", cwd=path)
            self.check("RS-02", "blocked", blocker="RS-01", cwd=path)
            self.assertEqual(list(snapshot(self.board("--feature", FEATURE, cwd=path))), [FEATURE])
            filtered = self.ok("tasks", "--feature", FEATURE, cwd=path)
            self.assertNotIn("D-01", filtered)
            self.assertIn("Container build", filtered)
        raw = json.dumps(json.loads(self.ok("task", "show", "RS-02", "--json")))
        text = " ".join(self.ok("task", "show", "RS-02").split())
        for field in SAMPLE.values():
            for value in field if isinstance(field, list) else [field]:
                self.assertIn(value, raw)
                self.assertIn(value, text)

    def test_2_review(self):
        self.plan()
        self.claim()
        self.check("RS-01", "building", "b1")
        self.ok("task", "submit", "RS-01")
        self.check("RS-01", "in review", "b1")
        self.check("RS-02", "blocked", blocker="RS-01")
        self.rejected("task", "integrate", "RS-01", "--commit", self.git("rev-parse", EPIC))
        self.ok("task", "reject", "RS-01", "--reviewer", "r1", "--reason", "Missing name")
        self.check("RS-01", "building", "b1")
        self.assertIn("Missing name", self.ok("task", "show", "RS-01"))
        self.check("RS-02", "blocked", blocker="RS-01")
        self.approve()
        self.check("RS-01", "approved", "b1")
        self.check("RS-02", "blocked", blocker="RS-01")
        self.rejected("task", "claim", "RS-02", "--owner", "b2")

    def test_3_integration(self):
        self.plan()
        self.claim()
        self.approve()
        for sha in ("f" * 40, self.sha):
            self.rejected("task", "integrate", "RS-01", "--commit", sha)
        self.land()
        self.ok("task", "integrate", "RS-01", "--commit", self.sha, cwd=self.right)
        self.check("RS-01", "done")
        self.assertIn(self.sha, self.ok("task", "show", "RS-01", "--json"))
        self.check("RS-02", "ready", cwd=self.left)

    def test_4_recovery(self):
        self.plan()
        self.claim()
        self.approve()
        self.land()
        self.ok("task", "integrate", "RS-01", "--commit", self.sha)
        barrier = Barrier(2)

        def compete(path):
            barrier.wait(timeout=5)
            return self.invoke("task", "claim", "RS-02", "--owner", path.name, cwd=path)

        paths = [self.left, self.right]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(compete, paths))
        winners = [p.name for p, r in zip(paths, results) if r.returncode == 0]
        self.assertEqual(len(winners), 1, results)
        loser = next(r for r in results if r.returncode)
        self.assertTrue(loser.stderr.strip())
        self.check("RS-02", "building", winners[0])
        self.ok("task", "submit", "RS-02")
        self.ok("task", "approve", "RS-02", "--reviewer", "r1")
        change = ("task", "reassign", "RS-02", "--owner", "b3")
        self.rejected(*change)
        self.ok(*change, "--reason", "Builder offline")
        self.check("RS-02", "building", "b3", cwd=self.right)
        self.assertIn("Builder offline", self.ok("task", "show", "RS-02"))
        self.rejected("task", "integrate", "RS-02", "--commit", self.sha)

    def test_5_replanning(self):
        self.plan()
        self.create("RS-03")
        self.create("RS-04", "RS-02")
        self.ok("task", "cancel", "RS-01", "--reason", "Scope changed")
        self.check("RS-02", "blocked", blocker="RS-01")
        edit = ("task", "dependencies", "RS-02")
        for bad in ("RS-04", "D-01", "RS-99"):
            self.rejected(*edit, "--replace", "RS-01", bad)
        self.ok(*edit, "--replace", "RS-01", "RS-03")
        self.check("RS-02", "blocked", blocker="RS-03")
        self.ok(*edit, "--remove", "RS-03")
        self.check("RS-02", "ready")

    def test_6_closure(self):
        self.plan()
        close = ("feature", "close", FEATURE)
        self.rejected(*close)
        self.claim()
        self.approve()
        self.land()
        self.ok("task", "integrate", "RS-01", "--commit", self.sha)
        self.ok("task", "cancel", "RS-02", "--reason", "Out of scope")
        self.check("RS-01", "done")
        self.create("RS-03", "RS-01")
        self.rejected(*close)
        self.ok("task", "cancel", "RS-03", "--reason", "Already covered")
        self.assertIn(FEATURE, snapshot(self.board()))
        self.ok(*close)
        self.assertEqual(list(snapshot(self.board())), ["docs"])
        self.assertNotIn("RS-01", self.ok("tasks"))
        self.assertIn("RS-01", self.ok("tasks", "--feature", FEATURE))
        self.rejected("task", "create", "--feature", FEATURE, "--brief", "-",
                      stdin=json.dumps(brief("RS-04")))

    def test_7_isolation(self):
        self.plan()
        for payload in ("{", "{}", json.dumps(brief("D-01")), json.dumps(brief("RS-03", "RS-99"))):
            self.rejected("task", "create", "--feature", FEATURE, "--brief", "-", stdin=payload)
        for path in (self.repo, self.left, self.right):
            self.git("add", "-A", cwd=path)
            self.assertEqual(self.git("status", "--porcelain", cwd=path), "")
        clone = self.root / "fresh"
        self.git("clone", "-q", "--no-local", str(self.repo), str(clone))
        self.assertEqual(self.board(cwd=clone), {"features": []})


if __name__ == "__main__":
    CLI = shutil.which(sys.argv[1] if len(sys.argv) > 1 else "seshat")
    if CLI:
        CLI = str(Path(CLI).absolute())
    else:
        Acceptance = unittest.skip("blocked: Seshat CLI unavailable")(Acceptance)
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(1 if not result.wasSuccessful() else 2 if result.skipped else 0)
