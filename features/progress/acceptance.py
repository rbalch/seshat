"""Exercise progress through the public CLI in disposable Git repositories."""

import json
import os
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

CLI = None
PR = "https://github.com/example/shop/pull/41"
SUITE = """import unittest
from pathlib import Path

class Acceptance(unittest.TestCase):
    def test_lookup(self):
        if Path("tripwire").exists():
            Path("ran-again").touch()

    def test_refund(self):
        self.assertTrue(Path("refund").exists(), "private assertion text")

    def test_export(self):
        if not Path("refund").exists():
            self.skipTest("private skip reason")
"""


class Project(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.root = self.home / "shop"
        self.root.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(
            HOME=temp.name,
            XDG_CONFIG_HOME=temp.name,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_TERMINAL_PROMPT="0",
            NO_COLOR="1",
            COLUMNS="60",
        )
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.folder = self.root / "features/orders"
        self.folder.mkdir(parents=True)
        (self.folder / "spec.md").write_text("# Refund orders\n")
        (self.folder / "acceptance.py").write_text(SUITE)
        self.commit("agreement")
        self.store = self.root / ".git/seshat/tasks.sqlite3"

    def git(self, *args):
        return subprocess.check_output(
            ["git", *args], cwd=self.root, env=self.env, text=True, timeout=15
        ).strip()

    def commit(self, message):
        self.git("add", ".")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def cli(self, command, *extra, code=0, cwd=None, data=None):
        result = subprocess.run(
            [CLI, *command.split(), *extra],
            check=False,
            cwd=cwd or self.root,
            env=self.env,
            input=json.dumps(data) if data else "",
            capture_output=True,
            text=True,
            timeout=20,
        )
        detail = f"{command}: exit {result.returncode}\n{result.stdout}{result.stderr}"
        if code is None:
            self.assertNotEqual(result.returncode, 0, detail)
        else:
            self.assertEqual(result.returncode, code, detail)
        if "--json" not in command:
            return result.stdout
        self.assertNotIn("\x1b", result.stdout)
        try:
            payload = json.loads(result.stdout)
        except ValueError:
            self.fail(f"Expected a JSON object from {detail}")
        self.assertIsInstance(payload, dict)
        return payload

    def register(self, name="orders"):
        self.git("branch", f"epic/{name}")
        self.cli(f"feature create {name} --branch epic/{name}")

    def create(self, key="O-1", needs=()):
        self.cli(
            "task create --feature orders --brief -",
            data={
                "id": key,
                "title": f"Build {key}",
                "scope": "Orders",
                "goal": "Refund orders",
                "checks": ["Check the receipt"],
                "references": ["features/orders/spec.md"],
                "depends_on": list(needs),
            },
        )

    def plan(self):
        self.register()
        self.create()
        self.cli("task claim O-1 --owner alex")

    def start(self):
        self.cli("feature baseline orders --json")
        self.commit("baseline")
        self.cli("feature start orders")
        self.git("switch", "-q", "epic/orders")
        self.create()
        self.cli("task claim O-1 --owner alex")

    def land(self):
        (self.root / "refund").touch()
        head = self.commit("refunds")
        self.cli("task submit O-1")
        self.cli("task approve O-1 --reviewer sam")
        self.cli("task integrate O-1 --commit " + head)
        return head

    def update(self, message, owner="alex", **kwargs):
        self.cli("task update O-1 --owner", owner, "--message", message, **kwargs)

    def timestamp(self, value):
        self.assertIsInstance(value, str)
        try:
            stamp = datetime.fromisoformat(value)
        except ValueError:
            self.fail(f"Expected ISO 8601 time, got {value!r}")
        self.assertEqual(stamp.utcoffset(), timedelta(0))
        return stamp


class FixtureCheck(Project):
    def test_branch_checks_and_review(self):
        self.start()
        run = self.cli("feature diff orders --json", code=1)
        self.assertEqual(run["counts"], {"passed": 1, "failed": 1, "blocked": 1})
        head = self.land()
        self.assertTrue(self.cli("feature report orders --json")["ready"])
        self.cli(f"feature review orders --pr {PR} --commit {head}")
        self.assertTrue(self.cli("tasks --json")["features"][0]["awaiting_review"])


class Acceptance(Project):
    def test_existing_views_keep_their_contract(self):
        self.plan()
        before = self.cli("tasks --json")
        task = self.cli("task show O-1 --json")
        self.assertEqual(before["features"][0]["tasks"], [task])
        self.assertNotIn("stage_since", task)
        self.assertNotIn("update", task)
        self.assertEqual(
            self.cli("next --json")["actions"],
            [
                {
                    "feature": "orders",
                    "branch": "epic/orders",
                    "action": "continue",
                    "id": "O-1",
                    "title": "Build O-1",
                    "owner": "alex",
                    "waiting_on": {},
                }
            ],
        )
        self.assertEqual(self.cli("tasks --json"), before)

    def test_restore_work_in_a_linked_worktree_only(self):
        self.plan()
        other = self.home / "builder"
        self.git("worktree", "add", "-q", "--detach", str(other))
        self.assertEqual(self.cli("tasks --json", cwd=other), self.cli("tasks --json"))
        clone = self.home / "other-clone"
        self.git("clone", "-q", "--no-local", str(self.root), str(clone))
        self.assertEqual(self.cli("tasks --json", cwd=clone)["features"], [])
        self.assertEqual(self.git("status", "--porcelain"), "")

    def snapshot(self, feature=None, **kwargs):
        option = f" --feature {feature}" if feature else ""
        result = self.cli("progress --json" + option, **kwargs)
        if kwargs.get("code", 0) == 0:
            for key in ("features", "events", "attention"):
                self.assertIsInstance(result.get(key), list, key)
            self.assertIsInstance(result.get("filter"), dict)
            for feature_row in result["features"]:
                self.assertIn("verification", feature_row)
                for task in feature_row["tasks"]:
                    self.assertIn("update", task)
                    self.assertIn("stage_since", task)
            for event in result["events"]:
                self.assertIn("feature", event)
                self.assertIn("action", event)
                self.timestamp(event.get("at"))
        return result

    def orders(self):
        data = self.snapshot("orders")
        self.assertEqual([f["name"] for f in data["features"]], ["orders"])
        return data["features"][0]

    def task(self, key="O-1"):
        tasks = {task["id"]: task for task in self.orders()["tasks"]}
        self.assertIn(key, tasks)
        return tasks[key]

    def test_idle_snapshot_does_not_initialize_a_store(self):
        refs = self.git("show-ref")
        result = self.snapshot()
        for key in ("features", "attention", "events"):
            self.assertEqual(result[key], [])
        self.assertEqual(result["filter"], {"feature": None, "hidden": 0})
        self.assertTrue(self.cli("progress").strip())
        self.assertFalse(self.store.parent.exists())
        self.assertEqual(self.git("show-ref"), refs)

    def test_base_discovery_stays_separate_from_local_progress(self):
        self.cli("feature baseline orders")
        self.commit("approved")
        self.git("config", "seshat.base", "refs/heads/main")
        result = self.snapshot()
        self.assertEqual(result["discovery"], [{"name": "orders", "status": "ready"}])
        self.assertEqual(result["features"], [])
        self.assertIn("orders", self.cli("progress"))
        self.assertFalse(self.store.exists())

    def test_broken_store_is_an_error(self):
        self.plan()
        self.store.write_bytes(b"invalid fixture")
        result = self.snapshot(code=None)
        self.assertTrue(result.get("error"))
        self.assertEqual(self.store.read_bytes(), b"invalid fixture")

    def test_old_store_keeps_unknown_times_until_a_real_transition(self):
        self.git("branch", "epic/orders")
        self.store.parent.mkdir()
        brief = {
            "id": "O-1",
            "title": "Refunds",
            "goal": "Refund orders",
            "scope": "Orders",
            "checks": ["Check totals"],
            "references": ["spec.md"],
            "depends_on": [],
        }
        state = {"owner": "alex", "stage": "building", "commit": None, "notes": ["prior correction"]}
        with closing(sqlite3.connect(self.store)) as db, db:
            db.executescript("""
                CREATE TABLE features(name TEXT PRIMARY KEY, branch TEXT NOT NULL, closed INTEGER NOT NULL,
                                      pr TEXT, review_commit TEXT);
                CREATE TABLE tasks(id TEXT PRIMARY KEY, feature TEXT NOT NULL REFERENCES features(name),
                                   brief TEXT NOT NULL, state TEXT NOT NULL);
                INSERT INTO features VALUES ('orders','epic/orders',0,NULL,NULL);
            """)
            db.execute(
                "INSERT INTO tasks VALUES ('O-1','orders',?,?)", (json.dumps(brief), json.dumps(state))
            )
        before = self.store.read_bytes()
        self.assertEqual(self.cli("task show O-1 --json")["notes"], state["notes"])
        self.assertIsNone(self.task()["stage_since"])
        self.assertEqual(self.snapshot()["events"], [])
        self.update("Denied", owner="sam", code=None)
        self.assertEqual(self.store.read_bytes(), before)
        self.cli("task submit O-1")
        task = self.task()
        self.timestamp(task["stage_since"])
        self.assertEqual(task["notes"], state["notes"])
        self.assertEqual(task["stage"], "in_review")

    def test_dependency_becomes_ready_only_after_integration(self):
        self.start()
        self.create("O-2", ["O-1"])
        self.cli("task submit O-1")
        self.cli("task approve O-1 --reviewer sam")
        blocked = self.task("O-2")
        self.assertEqual(blocked["stage"], "blocked")
        self.assertEqual(blocked["dependency_stages"], {"O-1": "approved"})
        before = self.timestamp(blocked["stage_since"])
        (self.root / "refund").touch()
        head = self.commit("land change")
        self.cli("task integrate O-1 --commit " + head)
        ready = self.task("O-2")
        self.assertEqual(ready["stage"], "ready")
        events = [e for e in self.snapshot()["events"] if e["action"] == "integrate"]
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertIn(head, str(event))
        self.assertGreaterEqual(self.timestamp(ready["stage_since"]), before)
        self.assertEqual(ready["stage_since"], event["at"])

    def test_milestone_visible_across_worktrees_without_changing_the_task(self):
        self.plan()
        other = self.home / "builder"
        self.git("worktree", "add", "-q", "--detach", str(other))
        before = self.task()
        self.timestamp(before["stage_since"])
        original = self.cli("tasks --json")
        self.update("Testing discounts", cwd=other)
        task = self.task()
        self.assertEqual(task["update"]["message"], "Testing discounts")
        self.timestamp(task["update"]["at"])
        self.assertEqual({**task, "update": None}, {**before, "update": None})
        self.assertEqual(self.cli("tasks --json"), original)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.snapshot(cwd=other), self.snapshot())

    def test_fresh_clone_has_no_updates_or_events(self):
        self.plan()
        self.update("Only in this clone")
        clone = self.home / "clean"
        self.git("clone", "-q", "--no-local", str(self.root), str(clone))
        data = self.snapshot(cwd=clone)
        self.assertEqual(data["features"], [])
        self.assertEqual(data["events"], [])
        self.assertNotIn("Only in this clone", str(data))

    def test_updates_require_current_builder_and_stay_in_history_on_handoff(self):
        self.plan()
        self.update("First try")
        self.cli("task reassign O-1 --owner sam --reason handoff")
        self.assertIsNone(self.task()["update"])
        events = self.snapshot()["events"]
        self.assertIn("First try", str(events))
        self.update("Wrong owner", code=None)
        self.update("  ", owner="sam", code=None)
        self.assertEqual(self.snapshot()["events"], events)
        self.update("New approach", owner="sam")
        self.cli("task submit O-1")
        before = self.snapshot()
        self.update("Too late", owner="sam", code=None)
        self.assertEqual(self.snapshot(), before)

    def test_review_correction_survives_restart(self):
        self.plan()
        self.cli("task submit O-1")
        self.cli("task reject O-1 --reviewer sam --reason", "Include tax")
        result = self.snapshot()
        self.assertEqual(result["attention"], [])
        events = result["events"]
        self.assertEqual([e["action"] for e in events[:3]], ["reject", "submit", "claim"])
        correction = events[0]
        self.assertEqual(correction["id"], "O-1")
        self.assertIn("sam", str(correction))
        self.assertIn("Include tax", str(correction))
        self.timestamp(correction["at"])
        self.cli("task approve O-1 --reviewer sam", code=None)
        self.assertEqual(self.snapshot()["events"], events)

    def test_filter_precedes_recent_event_limit(self):
        self.plan()
        self.cli("feature decision orders --id tax --request IncludeTax")
        for i in range(51):
            self.update(f"Update-{i:02d}")
        self.register("export")
        self.cli("feature decision export --id tax --request AnotherRequest")
        result = self.snapshot("orders")
        self.assertEqual(result["filter"], {"feature": "orders", "hidden": 1})
        self.assertEqual([row["request"] for row in result["attention"]], ["IncludeTax"])
        self.assertEqual(len(result["events"]), 50)
        for index, event in enumerate(result["events"]):
            self.assertEqual(event["feature"], "orders")
            self.assertEqual(event["action"], "update")
            self.assertIn(f"Update-{50 - index:02d}", str(event))
        empty = self.snapshot("absent")
        self.assertEqual(empty["filter"], {"feature": "absent", "hidden": 2})
        for key in ("features", "events", "attention"):
            self.assertEqual(empty[key], [])
        self.assertIn("absent", self.cli("progress --feature absent"))

    def test_decisions_are_scoped_and_answers_are_optional(self):
        self.plan()
        self.register("export")
        for feature in ("orders", "export"):
            self.cli(f"feature decision {feature} --id rounding --request", f"Rule for {feature}")
        self.cli("feature decision export --id rounding --resolve")
        waiting = self.snapshot()["attention"]
        self.assertEqual(len(waiting), 1)
        self.assertEqual(waiting[0]["feature"], "orders")
        self.assertEqual(waiting[0]["kind"], "decision")
        self.assertEqual(waiting[0]["id"], "rounding")
        self.assertEqual(waiting[0]["request"], "Rule for orders")
        self.cli("feature decision orders --id rounding --resolve --answer", "Round each line")
        result = self.snapshot("orders")
        self.assertEqual(result["attention"], [])
        for value in ("rounding", "Rule for orders", "Round each line"):
            self.assertIn(value, str(result["events"]))
        self.assertNotIn("Round each line", str(self.snapshot("export")))

    def test_invalid_decisions_leave_no_history(self):
        self.plan()
        cmd = "feature decision orders --id rounding"
        self.cli(cmd + " --request", "Round up or down")
        before = self.snapshot()
        for suffix in (("--request", "Duplicate"), ("--resolve", "--answer", " "), ("--answer", "Orphan")):
            self.cli(cmd, *suffix, code=None)
        self.cli("feature decision orders --id absent --resolve", code=None)
        self.cli("feature decision orders --id other --request", "  ", code=None)
        self.assertEqual(self.snapshot(), before)

    def test_pr_attention_ends_when_follow_up_work_starts(self):
        self.start()
        head = self.land()
        self.cli(f"feature review orders --pr {PR} --commit {head}")
        data = self.snapshot()
        self.assertEqual([(item["kind"], item["pr"]) for item in data["attention"]], [("pr", PR)])
        self.assertIn(PR, str(data["events"]))
        self.create("O-2")
        self.assertEqual(self.snapshot()["attention"], [])
        self.assertEqual(self.orders()["pr"], PR)

    def test_failed_and_blocked_checks_survive_without_rerunning(self):
        self.start()
        self.assertIsNone(self.orders()["verification"])
        run = self.cli("feature diff orders --json", code=1)
        (self.root / "tripwire").touch()
        data = self.snapshot("orders")
        result = data["features"][0]["verification"]
        self.assertEqual(result["revision"], run["revision"])
        self.timestamp(result["at"])
        self.assertEqual(result["counts"], run["counts"])
        self.assertCountEqual(result["unmet"], ["test_refund", "test_export"])
        self.assertEqual(result["outcomes"], {"test_refund": "failed", "test_export": "blocked"})
        self.assertEqual(data["attention"], [])
        self.assertNotIn("private assertion text", str(data))
        self.assertNotIn("private skip reason", str(data))
        self.assertIn("diff", [e["action"] for e in data["events"]])
        self.assertFalse((self.root / "ran-again").exists())

    def test_older_revision_is_stale(self):
        self.start()
        self.cli("feature diff orders --json", code=1)
        saved = self.orders()["verification"]
        self.assertFalse(saved["stale"])
        (self.root / "refund").touch()
        self.commit("new tip")
        after = self.orders()["verification"]
        self.assertTrue(after["stale"])
        self.assertEqual(after["revision"], saved["revision"])
        self.assertIn("stale", self.cli("progress").lower())

    def test_dirty_verify_and_clean_report(self):
        self.start()
        (self.root / "refund").touch()
        self.cli("feature verify orders --json")
        self.assertTrue(self.orders()["verification"]["stale"])
        head = self.land()
        report = self.cli("feature report orders --json")
        self.assertTrue(report["ready"])
        saved = self.orders()["verification"]
        self.assertEqual(saved["revision"], head)
        self.assertFalse(saved["stale"])
        self.assertEqual(saved["counts"]["passed"], 3)
        self.assertEqual(saved["unmet"], [])
        events = self.snapshot()["events"]
        self.assertIn("verify", [e["action"] for e in events])
        self.assertIn("report", [e["action"] for e in events])

    def test_broken_runner_replaces_success_without_private_details(self):
        self.start()
        self.land()
        self.cli("feature verify orders --json")
        (self.folder / "acceptance.py").write_text("raise RuntimeError('private runner text')")
        self.cli("feature verify orders --json", code=2)
        data = self.snapshot()
        saved = data["features"][0]["verification"]
        self.assertTrue(saved["error"])
        self.assertIsNone(saved.get("counts"))
        self.assertNotIn("private runner text", str(data))
        self.assertNotIn("Traceback", str(data))
        self.assertNotIn(str(self.home), str(data))

    def test_another_branch_cannot_replace_results(self):
        self.start()
        self.cli("feature verify orders --json", code=1)
        result = self.orders()["verification"]
        self.assertEqual(result["counts"]["failed"], 1)
        self.git("switch", "-q", "main")
        (self.root / "refund").touch()
        self.cli("feature verify orders --json")
        self.assertEqual(self.orders()["verification"], result)

    def test_text_explains_work_and_renders_messages_literally(self):
        self.start()
        self.create("O-2", ["O-1"])
        self.update("Testing [red]tax[/red]\x1b[2J")
        self.cli("feature decision orders --id rounding --request", "Choose a rule")
        self.cli("feature diff orders --json", code=1)
        self.register("export")
        text = self.cli("progress --feature orders")
        self.assertNotIn("\x1b", text)
        self.assertNotIn("epic/export", text)
        flat = " ".join(text.lower().split())
        for value in (
            "orders",
            "o-1",
            "o-2",
            "alex",
            "[red]tax[/red]",
            "choose a rule",
            "test_refund",
            "test_export",
        ):
            self.assertIn(value, flat)
        self.assertNotIn("private", flat)
