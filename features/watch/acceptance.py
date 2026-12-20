"""Exercise the watch snapshots and a running terminal in disposable Git repositories."""

import json
import os
import select
import subprocess
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path

CLI = None
PR = "https://github.com/example/orders/pull/41"
SUITE = """import unittest
from pathlib import Path

class Acceptance(unittest.TestCase):
    def test_basic(self):
        self.assertTrue(True)

    def test_refund(self):
        if Path("tripwire").exists():
            Path("unexpected-run").touch()
        self.assertTrue(Path("refund").exists(), "private failure text")

    def test_pending(self):
        if not Path("refund").exists():
            self.skipTest("not available")
"""


class Project(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = self.home / "project"
        self.root.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=temp.name, GIT_CONFIG_NOSYSTEM="1", NO_COLOR="1", TERM="xterm-256color")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.folder = self.root / "features/orders"
        self.folder.mkdir(parents=True)
        (self.folder / "spec.md").write_text("Refund an order.\n")
        (self.folder / "acceptance.py").write_text(SUITE)
        self.commit("agreement")

    def git(self, *args):
        return subprocess.check_output(
            ["git", *args], cwd=self.root, env=self.env, text=True, timeout=15
        ).strip()

    def commit(self, message):
        self.git("add", ".")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def cli(self, command, *, cwd=None, data=None, code=0, extra=()):
        run = subprocess.run(
            [CLI, *command.split(), *extra],
            input=json.dumps(data) if data else "",
            text=True,
            capture_output=True,
            cwd=cwd or self.root,
            env=self.env,
            check=False,
            timeout=20,
        )
        details = f"{command}\n{run.stdout}{run.stderr}"
        if code is None:
            self.assertNotEqual(run.returncode, 0, details)
        else:
            self.assertEqual(run.returncode, code, details)
        if "--json" in command:
            try:
                return json.loads(run.stdout)
            except ValueError:
                self.fail(f"Expected a JSON response for {details}")
        return run.stdout

    def start(self):
        self.cli("feature baseline orders")
        self.commit("spec")
        self.cli("feature start orders")
        self.git("switch", "-q", "epic/orders")
        self.task("O-2")

    def task(self, key, name="orders", deps=()):
        self.cli(
            f"task create --feature {name} --brief -",
            data={
                "id": key,
                "title": f"Build {key}",
                "goal": "Write output",
                "scope": "One file",
                "checks": ["Read the file"],
                "references": ["spec.md"],
                "depends_on": list(deps),
            },
        )

    def second_feature(self):
        self.git("branch", "epic/export")
        self.cli("feature create export --branch epic/export")
        self.task("E-1", "export")

    def snapshot(self, name=None):
        option = f" --feature {name}" if name else ""
        return self.cli("watch --json" + option)

    def orders(self):
        data = self.snapshot("orders")
        self.assertEqual([f["name"] for f in data["features"]], ["orders"])
        return data["features"][0]

    def update(self, text, owner="alex", **kwargs):
        self.cli(f"task update O-2 --owner {owner} --message", extra=(text,), **kwargs)

    def timestamp(self, value):
        self.assertIsInstance(value, str)
        try:
            stamp = datetime.fromisoformat(value)
        except ValueError:
            self.fail(f"Expected ISO time, got {value!r}")
        self.assertEqual(stamp.utcoffset(), timedelta(0))

    def land(self):
        self.cli("task claim O-2 --owner alex")
        (self.root / "refund").touch()
        self.cli("task submit O-2")
        self.cli("task approve O-2 --reviewer audit")
        head = self.commit("deliver refunds")
        self.cli("task integrate O-2 --commit " + head)
        return head


class FixtureCheck(Project):
    def test_verification_and_handoff(self):
        self.start()
        result = self.cli("feature diff orders --json", code=1)
        self.assertEqual(result["counts"], {"passed": 1, "failed": 1, "blocked": 1})
        head = self.land()
        self.assertTrue(self.cli("feature report orders --json")["ready"])
        self.cli(f"feature review orders --pr {PR} --commit {head}")
        self.assertTrue(self.cli("tasks --json")["features"][0]["awaiting_review"])


class Acceptance(Project):
    def test_idle_clone_is_read_only(self):
        before = self.git("show-ref")
        data = self.snapshot()
        for field in ("features", "attention", "events"):
            self.assertEqual(data.get(field), [])
        self.assertFalse((self.root / ".git/seshat").exists())
        self.assertEqual(self.git("show-ref"), before)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_snapshot_tracks_tasks_and_blockers(self):
        self.start()
        self.task("O-3", deps=["O-2"])
        self.cli("task claim O-2 --owner alex")
        rows = {row["id"]: row for row in self.orders()["tasks"]}
        self.assertEqual((rows["O-2"]["owner"], rows["O-2"]["stage"]), ("alex", "building"))
        self.timestamp(rows["O-2"].get("stage_since"))
        self.assertEqual(rows["O-3"]["stage"], "blocked")
        self.assertIn("O-2", rows["O-3"]["dependency_stages"])
        self.assertEqual(self.snapshot()["attention"], [])

    def test_progress_from_another_worktree(self):
        self.start()
        other = self.home / "builder"
        self.git("worktree", "add", "-q", "--detach", str(other))
        self.cli("task claim O-2 --owner alex", cwd=other)
        before = self.orders()["tasks"][0]
        self.update("Testing refunds", cwd=other)
        task = self.orders()["tasks"][0]
        self.assertEqual(task["update"]["message"], "Testing refunds")
        self.timestamp(task["update"]["at"])
        for field in ("owner", "stage", "stage_since", "notes"):
            self.assertEqual(task[field], before[field])
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_updates_follow_ownership(self):
        self.start()
        self.cli("task claim O-2 --owner alex")
        self.update("First pass")
        self.cli("task reassign O-2 --owner sam --reason handoff")
        self.assertIsNone(self.orders()["tasks"][0]["update"])
        before = self.snapshot()["events"]
        self.assertIn("First pass", str(before))
        self.update("Wrong owner", code=None)
        self.update("  ", owner="sam", code=None)
        self.assertEqual(self.snapshot()["events"], before)
        self.update("Second pass", owner="sam")
        self.cli("task submit O-2")
        self.update("Too late", owner="sam", code=None)
        self.assertNotIn("Too late", str(self.snapshot()))

    def test_review_history_survives_restart(self):
        self.start()
        self.cli("task claim O-2 --owner alex")
        self.cli("task submit O-2")
        self.cli("task reject O-2 --reviewer audit --reason missing-refund")
        data = self.snapshot()
        self.assertEqual(data["attention"], [])
        events = data["events"]
        self.assertEqual([e["action"] for e in events[:3]], ["reject", "submit", "claim"])
        self.assertIn("missing-refund", str(events[0]))
        self.assertIn("audit", str(events[0]))
        self.assertIn("O-2", str(events[0]))
        self.timestamp(events[0]["at"])
        self.assertEqual(self.snapshot()["events"], events)

    def test_filter_and_recent_history(self):
        self.start()
        self.cli("task claim O-2 --owner alex")
        for i in range(51):
            self.update(f"Checkpoint-{i:02d}")
        self.second_feature()
        self.cli("feature decision export --id tax --request IncludeTax")
        data = self.snapshot("orders")
        self.assertEqual(data["filter"]["feature"], "orders")
        self.assertEqual(data["filter"]["hidden"], 1)
        self.assertEqual([f["name"] for f in data["features"]], ["orders"])
        self.assertEqual(data["attention"], [])
        self.assertEqual(len(data["events"]), 50)
        self.assertTrue(all(row["feature"] == "orders" for row in data["events"]))
        self.assertIn("Checkpoint-50", str(data["events"][0]))
        self.assertNotIn("Checkpoint-00", str(data["events"]))
        self.assertEqual(len(self.snapshot()["features"]), 2)
        empty = self.snapshot("absent")
        self.assertEqual(empty["filter"]["hidden"], 2)
        self.assertEqual(empty["features"], [])

    def test_developer_decisions(self):
        self.start()
        self.second_feature()
        for name in ("orders", "export"):
            self.cli(f"feature decision {name} --id rounding --request Round-{name}")
        self.cli("feature decision export --id rounding --resolve")
        attention = self.snapshot()["attention"]
        self.assertEqual([(r["feature"], r["kind"]) for r in attention], [("orders", "decision")])
        self.assertIn("Round-orders", str(attention))
        self.cli("feature decision orders --id rounding --resolve")
        self.assertEqual(self.snapshot()["attention"], [])

    def test_pr_attention_ends_on_follow_up(self):
        self.start()
        head = self.land()
        self.cli(f"feature review orders --pr {PR} --commit {head}")
        attention = self.snapshot()["attention"]
        self.assertEqual([(r["feature"], r["kind"]) for r in attention], [("orders", "pr")])
        self.assertIn(PR, str(attention))
        self.task("O-3")
        self.assertEqual(self.snapshot()["attention"], [])

    def test_last_comparison_is_not_a_live_run(self):
        self.start()
        self.assertIsNone(self.orders()["verification"])
        run = self.cli("feature diff orders --json", code=1)
        (self.root / "tripwire").touch()
        self.commit("advance branch")
        data = self.snapshot()
        check = data["features"][0]["verification"]
        self.assertEqual(check["revision"], run["revision"])
        self.assertEqual(check["counts"], run["counts"])
        self.assertCountEqual(check["unmet"], ["test_refund", "test_pending"])
        self.timestamp(check["at"])
        self.assertTrue(check["stale"])
        self.assertEqual(data["attention"], [])
        self.assertNotIn("private failure text", str(data))
        self.assertFalse((self.root / "unexpected-run").exists())

    def test_dirty_run_and_report(self):
        self.start()
        (self.root / "refund").touch()
        self.cli("feature verify orders --json")
        self.assertTrue(self.orders()["verification"]["stale"])
        head = self.land()
        self.cli("feature report orders --json")
        check = self.orders()["verification"]
        self.assertEqual(check["revision"], head)
        self.assertEqual(check["counts"]["passed"], 3)
        self.assertFalse(check["stale"])

    def test_broken_run_replaces_success(self):
        self.start()
        self.land()
        self.cli("feature verify orders --json")
        (self.folder / "acceptance.py").write_text("raise RuntimeError('private runner text')")
        self.cli("feature verify orders --json", code=2)
        check = self.orders()["verification"]
        self.assertIsInstance(check, dict)
        self.assertTrue(check.get("error"))
        self.assertNotIn("private runner text", str(check))
        self.assertIsNone(check.get("counts"))

    def test_another_branch_cannot_replace_results(self):
        self.start()
        run = self.cli("feature verify orders --json", code=1)
        self.git("switch", "-q", "main")
        (self.root / "refund").touch()
        self.cli("feature verify orders --json")
        check = self.orders()["verification"]
        self.assertEqual(check["counts"], run["counts"])
        self.assertEqual(check["revision"], run["revision"])

    def test_broken_store_is_not_empty(self):
        self.start()
        (self.root / ".git/seshat/tasks.sqlite3").write_bytes(b"broken fixture")
        self.assertIn("error", self.cli("watch --json", code=None))

    def test_live_refresh_and_clear_filter(self):
        if not hasattr(os, "openpty"):
            self.skipTest("Live terminal check needs a pseudo-terminal")
        import termios

        self.start()
        self.second_feature()
        self.cli("task claim O-2 --owner alex")
        master, terminal = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, terminal)
        termios.tcsetwinsize(terminal, (42, 150))
        with subprocess.Popen(
            [CLI, "watch", "--feature", "orders"],
            cwd=self.root,
            env=self.env,
            stdin=terminal,
            stdout=terminal,
            stderr=terminal,
            start_new_session=True,
        ) as process:

            def wait_for(token, seconds=5):
                deadline = time.monotonic() + seconds
                output = bytearray()
                while time.monotonic() < deadline:
                    if select.select([master], [], [], 0.1)[0]:
                        output.extend(os.read(master, 65536))
                        if token in output:
                            return
                    if process.poll() is not None:
                        break
                self.fail(f"Did not see {token!r} in the running dashboard. Last bytes: {output[-240:]!r}")

            try:
                wait_for(b"O-2")
                self.update("CheckingRefunds")
                # Allow one second beyond the refresh interval for process scheduling.
                wait_for(b"CheckingRefunds", 3)
                os.write(master, b"a")
                wait_for(b"E-1")
                os.write(master, b"q")
                try:
                    self.assertEqual(process.wait(timeout=5), 0)
                except subprocess.TimeoutExpired:
                    self.fail("q did not exit watch")
            finally:
                if process.poll() is None:
                    process.kill()
