"""Exercise the public CLI and committed ledger in disposable repositories."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CLI = None
RULE = "clean-json"
SOURCE = "features/export/spec.md"
PROOF = "tests/test_output.py"
SUITE = """import unittest

class Acceptance(unittest.TestCase):
    def test_export(self):
        self.assertTrue(True)
"""
CHECK = """import json
import unittest


def clean_output(text):
    try:
        return isinstance(json.loads(text), dict)
    except ValueError:
        return False


class Proof(unittest.TestCase):
    def test_rejects_bad(self):
        self.assertFalse(clean_output('Loading {"rows":[]}'))

    def test_accepts_good(self):
        self.assertTrue(clean_output('{"rows":[]}'))
"""


def finding(occurrence, kind="checkable", **changes):
    row = {
        "feature": "export",
        "rule": RULE,
        "occurrence": occurrence,
        "kind": kind,
        "evidence": f"{occurrence} printed Loading before JSON.",
        "correction": "Use stderr.",
    }
    if kind == "checkable":
        row["source"] = SOURCE
    if kind == "covered":
        row["source"] = PROOF
    return {**row, **changes}


class Project(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=directory.name, GIT_CONFIG_NOSYSTEM="1", NO_COLOR="1")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.write(".gitignore", "__pycache__/\n")
        self.write(SOURCE, "All commands must print one JSON object in --json mode.\n")
        self.write("features/export/acceptance.py", SUITE)
        self.commit()
        self.cli("feature baseline export")
        self.commit()
        self.cli("feature start export")
        self.git("switch", "-q", "epic/export")

    def write(self, path, content):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content)

    def git(self, *args):
        return subprocess.check_output(
            ["git", *args], cwd=self.root, env=self.env, text=True, timeout=15
        ).strip()

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")

    def cli(self, command, data=None, *, code=0, plain=False, cwd=None):
        args = [CLI, *command.split()]
        if not plain:
            args.append("--json")
        result = subprocess.run(
            args,
            check=False,
            input=json.dumps(data) if data else "",
            cwd=cwd or self.root,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        detail = f"{command}: {result.stderr}{result.stdout}"
        if code is None:
            self.assertNotEqual(result.returncode, 0, detail)
        else:
            self.assertEqual(result.returncode, code, detail)
        if plain:
            return result.stdout
        try:
            return json.loads(result.stdout)
        except ValueError:
            self.fail(f"Expected a JSON response for {detail}")

    def land(self):
        self.cli(
            "task create --feature export --brief -",
            {
                "id": "E1",
                "title": "Export",
                "goal": "Print JSON",
                "scope": "One command",
                "checks": ["Read output"],
                "references": [SOURCE],
                "depends_on": [],
            },
            plain=True,
        )
        self.cli("task claim E1 --owner b", plain=True)
        self.cli("task submit E1", plain=True)
        self.cli("task approve E1 --reviewer r", plain=True)
        self.cli("task integrate E1 --commit " + self.git("rev-parse", "HEAD"), plain=True)

    def seed(self, *rows):
        # Seed committed records directly so reads do not depend on the writer.
        for i, row in enumerate(rows, 1):
            key = f"F-{i}"
            self.write(f"ledger/findings/{key}.json", json.dumps(dict(row, id=key)))

    def three(self):
        self.seed(*(finding(name) for name in ("export", "show", "list")))

    def control(self):
        self.three()
        self.write(PROOF, CHECK)
        self.write(
            f"ledger/controls/{RULE}.json",
            json.dumps(
                {
                    "rule": RULE,
                    "source": SOURCE,
                    "decision": "Reuse the output validator.",
                    "findings": ["F-1", "F-2", "F-3"],
                    "target": PROOF + "::clean_output",
                    "proof": PROOF,
                }
            ),
        )
        self.commit()

    def actions(self):
        return self.cli("next --feature export")["actions"]

    def rule_actions(self):
        return [(a["action"], a.get("count")) for a in self.actions() if a.get("rule") == RULE]

    def report(self, **kwargs):
        return self.cli("feature report export", **kwargs)


class FixtureCheck(Project):
    def test_project(self):
        self.write(PROOF, CHECK)
        subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"],
            cwd=self.root,
            env=self.env,
            check=True,
        )
        self.commit()
        self.land()
        self.assertTrue(self.report()["ready"])


class Acceptance(Project):
    def test_parallel_records(self):
        rows = [finding("one"), finding("two")]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda row: self.cli("finding record --brief -", row), rows))
        self.assertEqual(len({r.get("id") for r in results}), 2)
        for row, saved in zip(rows, results, strict=True):
            self.assertTrue(row.items() <= saved.items())
            path = self.root / "ledger" / "findings" / (saved["id"] + ".json")
            self.assertTrue(path.is_file())
            self.assertEqual(json.loads(path.read_text()), saved)
        self.commit()
        self.assertEqual(self.cli("findings")["rules"][RULE]["count"], 2)

    def test_incomplete_record(self):
        for key in ("evidence", "correction", "source"):
            row = finding("one")
            del row[key]
            self.assertIn("error", self.cli("finding record --brief -", row, code=None))
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_shared_mistake(self):
        self.seed(finding("printer"), finding("printer"), finding("printer"))
        self.commit()
        self.assertEqual(self.rule_actions(), [])
        rule = self.cli("findings")["rules"][RULE]
        self.assertEqual(rule["count"], 1)
        self.assertEqual(len(rule["findings"]), 3)
        self.assertIn(RULE, self.cli("findings", plain=True))

    def test_warn_across_features(self):
        self.write("features/older/spec.md", "Only print JSON.\n")
        self.seed(finding("show", feature="older", source="features/older/spec.md"), finding("export"))
        self.commit()
        self.git("switch", "-q", "main")
        self.assertIn("plan", [a["action"] for a in self.actions()])
        self.assertEqual(self.rule_actions(), [("warn", 2)])

    def test_third_mistake_survives_restart(self):
        self.three()
        self.commit()
        for _ in range(2):
            self.assertEqual(self.rule_actions(), [("promote", 3)])
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_missing_promotion_blocks_readiness(self):
        self.three()
        self.commit()
        self.land()
        result = self.report(code=1)
        self.assertFalse(result["ready"])
        self.assertIn(RULE, str(result["reasons"]))

    def test_false_alarm(self):
        self.three()
        self.commit()
        self.cli("finding dismiss F-3 --reason fixture-output", plain=True)
        self.commit()
        rule = self.cli("findings")["rules"][RULE]
        self.assertEqual((rule["count"], rule["false_alarms"]), (2, 1))
        self.assertIn("fixture-output", str(rule["findings"]))
        self.assertIn("list printed Loading", str(rule["findings"]))
        self.assertEqual(self.rule_actions(), [("warn", 2)])

    def test_advice_stays_optional(self):
        self.seed(*(finding(str(i), "advisory", rule="short-names") for i in range(3)))
        self.commit()
        self.land()
        self.assertTrue(self.report()["ready"])
        self.assertIn("short-names", self.report(plain=True))
        self.assertFalse(any(a["action"] == "promote" for a in self.actions()))

    def test_policy_needs_developer(self):
        self.seed(*(finding(str(i), "policy", rule="require-json") for i in range(3)))
        self.commit()
        self.land()
        result = self.report()
        self.assertTrue(result["ready"])
        self.assertIn("require-json", str(result))
        text = self.report(plain=True)
        self.assertIn("require-json", text)
        self.assertRegex(text.lower(), "policy|decision")
        self.assertFalse(any(a["action"] == "promote" for a in self.actions()))

    def test_existing_coverage(self):
        self.write(PROOF, CHECK)
        self.seed(*(finding(str(i), "covered") for i in range(3)))
        self.commit()
        self.land()
        self.assertTrue(self.report()["ready"])
        self.assertNotIn("promote", [a["action"] for a in self.actions()])
        self.assertIn(PROOF, self.report(plain=True).replace(r"\_", "_"))

    def test_next_never_runs_proof(self):
        self.control()
        self.write(PROOF, "from pathlib import Path\nPath('ran').touch()\n" + CHECK)
        self.commit()
        self.assertIn("plan", [a["action"] for a in self.actions()])
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_control_rejects_duplicate_evidence(self):
        self.control()
        self.seed(finding("printer"), finding("printer"), finding("printer"))
        self.commit()
        self.land()
        result = self.report(code=None)
        self.assertFalse(result.get("ready"))
        self.assertIn(RULE, str(result))

    def test_proof_in_fresh_clone(self):
        self.control()
        clone = self.root / "clone"
        self.git("clone", "-q", "--no-local", ".", str(clone))
        self.assertEqual(self.cli("tasks", cwd=clone)["features"], [])
        self.assertEqual(self.cli("findings", cwd=clone)["rules"][RULE]["count"], 3)
        self.assertTrue(self.cli("control verify " + RULE, cwd=clone).get("passed"))
        (clone / PROOF).write_text(CHECK.replace("return False", "return True"))
        self.assertFalse(self.cli("control verify " + RULE, cwd=clone, code=1).get("passed", True))

    def test_report_rechecks_both_examples(self):
        self.control()
        self.land()
        self.assertTrue(self.report()["ready"])
        for value in ("True", "False"):
            self.write(PROOF, CHECK.replace("return isinstance(json.loads(text), dict)", "return " + value))
            self.commit()
            result = self.report(code=1)
            self.assertFalse(result["ready"])
            self.assertIn(RULE, str(result["reasons"]))
        self.write(PROOF, CHECK)
        self.commit()
        self.assertTrue(self.report()["ready"])
        text = self.report(plain=True)
        self.assertIn(RULE, text)
        self.assertIn("Reuse the output validator", text)
        self.assertEqual(self.git("diff", "main", "--", "features/export"), "")

    def test_incomplete_proof(self):
        self.control()
        self.land()
        for broken in (
            CHECK.replace("test_accepts_good", "unused"),
            CHECK.replace("self.assertFalse", "self.skipTest('missing')\n        self.assertFalse"),
            CHECK.replace("return False", "raise RuntimeError('broken')"),
        ):
            self.write(PROOF, broken)
            self.commit()
            result = self.report(code=None)
            self.assertFalse(result.get("ready"))
            self.assertIn(RULE, str(result))
        (self.root / PROOF).unlink()
        self.commit()
        result = self.report(code=None)
        self.assertFalse(result.get("ready"))
        self.assertIn(RULE, str(result))

    def test_recurrence_after_promotion(self):
        self.control()
        self.assertEqual(self.rule_actions(), [])
        self.write("ledger/findings/F-4.json", json.dumps(finding("summary", id="F-4")))
        self.commit()
        self.assertEqual(self.rule_actions(), [("investigate", 4)])
