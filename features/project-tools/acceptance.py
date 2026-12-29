"""Exercise project tools through the public CLI in disposable Git repositories."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI = None
SCRIPT = """import json
import sys
from pathlib import Path

Path("ran").touch()
print(json.dumps([Path.cwd().name, sys.argv[1:], sys.stdin.read()]))
print("diagnostic", file=sys.stderr)
sys.exit(7 if "--fail" in sys.argv else 0)
"""


def example(feature="orders"):
    return {
        "feature": feature,
        "activity": "prepare-pr",
        "goal": "Prepare a PR from verified results",
        "steps": ["Read the report", "Preview the text"],
        "inputs": ["feature"],
        "variation": f"Preview for {feature}",
        "evidence": f"features/{feature}/result.md",
    }


class Project(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "repo"
        self.root.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=temp.name, XDG_CONFIG_HOME=temp.name, GIT_CONFIG_NOSYSTEM="1", NO_COLOR="1")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("commit", "-qm", "start", "--allow-empty")
        self.tools = self.root / ".seshat/tools"
        self.records = self.root / ".seshat/observations"
        self.command = [sys.executable, "preview.py"]

    def git(self, *args, cwd=None):
        return subprocess.check_output(
            ["git", *args], cwd=cwd or self.root, env=self.env, text=True, timeout=15
        ).strip()

    def install(self, name="prepare-pr"):
        folder = self.tools / name
        folder.mkdir(parents=True)
        (self.root / "preview.py").write_text(SCRIPT)
        path = folder / "tool.toml"
        path.write_text(
            f'description = "Preview the PR"\nwhen = "Before review"\ncommand = {json.dumps(self.command)}\n'
        )
        return path

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "share")

    def call(self, *args, cwd=None, stdin="", code=0):
        run = subprocess.run(
            [CLI, *args],
            input=stdin,
            cwd=cwd or self.root,
            env=self.env,
            text=True,
            capture_output=True,
            timeout=15,
            check=False,
        )
        message = f"{args}: {run.stdout} {run.stderr}"
        if code is None:
            self.assertNotEqual(run.returncode, 0, message)
        else:
            self.assertEqual(run.returncode, code, message)
        return run

    def read(self, *args, cwd=None, data=None, error=False):
        run = self.call(
            *args,
            "--json",
            cwd=cwd,
            stdin=json.dumps(data) if data is not None else "",
            code=None if error else 0,
        )
        try:
            row = json.loads(run.stdout)
        except ValueError:
            self.fail(f"Expected JSON for {args}: {run.stdout} {run.stderr}")
        self.assertIsInstance(row, dict)
        if error:
            self.assertTrue(row.get("error"), row)
        else:
            self.assertNotIn("error", row)
        return row

    def observe(self, feature, cwd=None):
        return self.read("tool", "observe", "--brief", "-", data=example(feature), cwd=cwd)

    def group(self, cwd=None):
        view = self.read("retro", cwd=cwd)
        self.assertIn("prepare-pr", view.get("activities", {}))
        return view["activities"]["prepare-pr"]


class FixtureCheck(Project):
    def test_script_and_git(self):
        self.install()
        self.commit()
        result = subprocess.run(
            [*self.command, "--fail"],
            cwd=self.root,
            env=self.env,
            text=True,
            capture_output=True,
            input="sample",
            check=False,
            timeout=5,
        )
        self.assertEqual(result.returncode, 7)
        self.assertEqual(json.loads(result.stdout), ["repo", ["--fail"], "sample"])
        self.assertEqual(self.git("status", "--porcelain"), "?? ran")


class Acceptance(Project):
    def test_empty_views_create_nothing(self):
        self.assertEqual(self.read("tool", "list").get("tools"), [])
        self.assertEqual(self.read("retro").get("activities"), {})
        self.assertFalse((self.root / ".seshat").exists())
        self.assertFalse((self.root / ".git/seshat").exists())

    def test_discover_from_subdirectory_without_running(self):
        folder = self.install().parent
        self.install("audit")
        self.commit()
        rows = self.read("tool", "list", cwd=folder).get("tools", [])
        self.assertEqual([row.get("name") for row in rows], ["audit", "prepare-pr"])
        self.assertEqual(rows[1].get("description"), "Preview the PR")
        self.assertEqual(rows[1].get("when"), "Before review")
        detail = self.read("tool", "show", "prepare-pr", cwd=folder)
        self.assertEqual(detail.get("command"), self.command)
        self.assertEqual(detail.get("runs"), {"passed": 0, "failed": 0})
        self.assertIn("prepare-pr", self.call("tool", "list").stdout)
        self.assertFalse((self.root / ".git/seshat").exists())
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_run_preserves_literal_arguments_streams_and_exit_code(self):
        folder = self.install().parent
        args = ["--fail", "two words", "$(touch injected)", "*", "--json"]
        run = self.call("tool", "run", "prepare-pr", "--", *args, cwd=folder, stdin="hello", code=7)
        self.assertEqual(run.stdout, json.dumps(["repo", args, "hello"]) + "\n")
        self.assertEqual(run.stderr, "diagnostic\n")
        self.assertFalse((self.root / "injected").exists())
        self.assertTrue((self.root / "ran").exists())

    def test_counts_stay_in_clone_and_span_worktrees(self):
        self.install()
        self.commit()
        other = self.base / "linked"
        self.git("worktree", "add", "-q", "--detach", str(other))
        self.call("tool", "run", "prepare-pr")
        self.call("tool", "run", "prepare-pr", "--", "--fail", cwd=other, code=7)
        counts = self.read("tool", "show", "prepare-pr").get("runs")
        self.assertEqual(counts, {"passed": 1, "failed": 1})
        for repo in (self.root, other):
            self.assertEqual(self.git("status", "--porcelain", cwd=repo), "?? ran")
        clone = self.base / "new"
        self.git("clone", "-q", str(self.root), str(clone))
        fresh = self.read("tool", "show", "prepare-pr", cwd=clone)
        self.assertEqual(fresh.get("runs"), {"passed": 0, "failed": 0})

    def test_unknown_tool_explains_error(self):
        self.read("tool", "show", "missing", error=True)
        run = self.call("tool", "run", "missing", code=None)
        self.assertIn("missing", run.stderr)

    def test_invalid_manifest_cannot_run(self):
        path = self.install()
        original = path.read_text()
        for bad in (
            "[",
            original.replace("Before review", " "),
            original.split("command =")[0] + 'command = "python3 preview.py"\n',
        ):
            path.write_text(bad)
            self.read("tool", "show", "prepare-pr", error=True)
            self.call("tool", "run", "prepare-pr", code=None)
            self.assertFalse((self.root / "ran").exists())

    def test_discovery_rejects_paths_and_symlinks(self):
        path = self.install()
        outside = self.root / "outside"
        path.parent.rename(outside)
        self.read("tool", "show", "../../outside", error=True)
        self.call("tool", "run", "../../outside", code=None)
        path.parent.symlink_to(outside, target_is_directory=True)
        self.read("tool", "list", error=True)
        self.call("tool", "run", "prepare-pr", code=None)
        path.parent.unlink()
        path.parent.mkdir()
        path.symlink_to(outside / "tool.toml")
        self.read("tool", "show", "prepare-pr", error=True)
        self.call("tool", "run", "prepare-pr", code=None)
        self.assertFalse((self.root / "ran").exists())

    def test_observation_round_trip(self):
        row = self.observe("orders")
        self.assertTrue(row.get("id"))
        self.assertEqual(row, example() | {"id": row["id"]})
        path = self.records / (row["id"] + ".json")
        self.assertTrue(path.is_file())
        self.assertEqual(json.loads(path.read_text()), row)
        self.assertEqual(self.group().get("observations"), [row])
        self.assertIn("prepare-pr", self.call("retro").stdout)

    def test_three_distinct_features_not_three_reports(self):
        for feature in ("orders", "orders", "orders", "refunds"):
            self.observe(feature)
        first = self.group()
        self.assertEqual(first.get("count"), 2)
        self.assertEqual(first.get("status"), "collecting")
        earlier = example("export") | {"inputs": ["feature", "PR number"], "variation": "Update an open PR"}
        recovered = self.read("tool", "observe", "--brief", "-", data=earlier)
        group = self.group()
        self.assertIn(recovered, group.get("observations", []))
        self.assertEqual(group.get("features"), ["export", "orders", "refunds"])
        self.assertEqual(group.get("count"), 3)
        self.assertEqual(group.get("status"), "candidate")
        self.assertEqual(len(group.get("observations", [])), 5)

    def test_activity_counts_do_not_mix(self):
        self.observe("orders")
        self.observe("refunds")
        other = example("export") | {"activity": "preview-release", "inputs": []}
        self.read("tool", "observe", "--brief", "-", data=other)
        self.assertEqual(self.group().get("count"), 2)
        activities = self.read("retro").get("activities", {})
        self.assertEqual(activities.get("preview-release", {}).get("count"), 1)

    def test_existing_tool_takes_precedence_without_execution(self):
        for feature in ("orders", "refunds", "export"):
            self.observe(feature)
        self.install()
        self.commit()
        self.assertEqual(self.group().get("status"), "available")
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertFalse((self.root / "ran").exists())

    def test_parallel_branches_combine_in_a_fresh_clone(self):
        self.observe("orders")
        self.commit()
        other = self.base / "other"
        self.git("worktree", "add", "-q", "-b", "parallel", str(other))
        self.observe("refunds")
        self.commit()
        self.observe("export", cwd=other)
        self.git("add", ".seshat", cwd=other)
        self.git("commit", "-qm", "export", cwd=other)
        self.git("merge", "-q", "--no-edit", "parallel")
        clone = self.base / "new"
        self.git("clone", "-q", str(self.root), str(clone))
        self.assertEqual(self.group(cwd=clone).get("status"), "candidate")
        self.assertEqual(self.git("status", "--porcelain", cwd=clone), "")

    def test_dismissals_keep_evidence_and_recompute(self):
        row = self.observe("orders")
        self.observe("refunds")
        self.observe("export")
        self.commit()
        for reason in ("Wrong activity", "Different goal"):
            self.read("tool", "dismiss", row["id"], "--reason", reason)
        self.assertEqual(self.git("diff", "HEAD"), "")
        self.assertEqual(len(list(self.records.glob("*.json"))), 5)
        group = self.group()
        self.assertIn(row, group.get("observations", []))
        self.assertEqual(group.get("status"), "collecting")
        self.assertEqual(group.get("count"), 2)
        reasons = {d.get("reason") for d in group.get("dismissals", []) if d.get("target") == row["id"]}
        self.assertEqual(reasons, {"Wrong activity", "Different goal"})
        self.observe("orders")
        self.assertEqual(self.group().get("status"), "candidate")

    def test_reject_bad_records_without_writing(self):
        for bad in ({"activity": "../x"}, {"feature": " "}, {"steps": []}, {"inputs": [4]}, {"evidence": ""}):
            self.read("tool", "observe", "--brief", "-", data=example() | bad, error=True)
        self.read("tool", "dismiss", "missing", "--reason", "wrong", error=True)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_refuse_redirected_observations(self):
        other = self.base / "outside"
        other.mkdir()
        self.records.parent.mkdir()
        self.records.symlink_to(other, target_is_directory=True)
        self.read("tool", "observe", "--brief", "-", data=example(), error=True)
        self.read("retro", error=True)
        self.assertEqual(list(other.iterdir()), [])

    def test_damaged_record_withholds_counts(self):
        self.records.mkdir(parents=True)
        (self.records / "broken.json").write_text("{")
        view = self.read("retro", error=True)
        self.assertIn("broken.json", view["error"])
        self.assertNotIn("activities", view)

    def test_existing_views_ignore_tool_evidence(self):
        self.records.mkdir(parents=True)
        (self.records / "broken.json").write_text("{")
        self.install()
        self.commit()
        self.assertEqual(self.read("next").get("actions"), [])
        self.assertEqual(self.read("findings").get("rules"), {})
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_retro_does_not_gate_feature_report(self):
        self.call("feature", "draft", "orders")
        suite = self.root / "features/orders/acceptance.py"
        suite.write_text(
            "from pathlib import Path\nimport unittest\n"
            "class Acceptance(unittest.TestCase):\n"
            "    def test_done(self):\n"
            "        self.assertTrue(Path('finished').exists())\n"
        )
        self.call("feature", "baseline", "orders")
        self.commit()
        self.read("feature", "start", "orders")
        self.git("switch", "-q", "epic/orders")
        brief = {
            "id": "D1",
            "title": "Finish",
            "goal": "Deliver",
            "scope": "One file",
            "checks": ["test_done"],
            "references": ["spec.md"],
            "depends_on": [],
        }
        self.call("task", "create", "--feature", "orders", "--brief", "-", stdin=json.dumps(brief))
        self.call("task", "claim", "D1", "--owner", "builder")
        (self.root / "finished").touch()
        self.commit()
        self.call("task", "submit", "D1")
        self.call("task", "approve", "D1", "--reviewer", "reviewer")
        self.call("task", "integrate", "D1", "--commit", self.git("rev-parse", "HEAD"))
        self.assertTrue(self.read("feature", "report", "orders").get("ready"))
        self.records.mkdir(parents=True)
        (self.records / "broken.json").write_text("{")
        self.commit()
        self.assertTrue(self.read("feature", "report", "orders").get("ready"))
