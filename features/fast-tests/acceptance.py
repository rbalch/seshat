"""Check collection and actual outcomes independently of the chosen speedup."""

import hashlib
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

# Keep the original IDs tied to this acceptance file even in a shallow clone.
IDS = Path(__file__).with_name("test-ids.txt")
DIGEST = "3d30084bd006e650539f091fb8885007a42703fa0c8ec48cf12a90e5a027665a"

SLOW_GH = "tests/test_watch.py::test_failed_gh_check[import time; time.sleep(60)]"

# Record outcomes in the process that ran each case. Workers never share a file.
PROBE = """
import os
from pathlib import Path
import pytest

@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    report = yield
    if report.when == "call" and report.passed and not hasattr(report, "wasxfail"):
        path = Path(os.environ["RESULTS"]) / f"{os.getpid()}.ids"
        with path.open("a") as stream:
            print(report.duration, item.nodeid, file=stream)
    return report

@pytest.hookimpl(tryfirst=True)
def pytest_runtest_call(item):
    if os.environ.get("FAIL_CASE") == item.nodeid:
        pytest.fail("fast-tests deliberate failure")
"""


def command(*args, env=None):
    return subprocess.run(
        args, check=False, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90
    )


class Acceptance(unittest.TestCase):
    def collection(self):
        result = command("uv", "run", "--locked", "pytest", "--collect-only", "-q", "tests")
        self.assertEqual(result.returncode, 0, result.stdout[-1000:])
        return {line for line in result.stdout.splitlines() if line.startswith("tests/") and "::" in line}

    def test_original_cases_remain(self):
        self.assertEqual(hashlib.sha256(IDS.read_bytes()).hexdigest(), DIGEST)
        missing = set(IDS.read_text().splitlines()) - self.collection()
        self.assertFalse(missing, f"Missing tests: {sorted(missing)}")

    def probed_run(self, *args, fail_case=""):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        (folder / "fast_tests_probe.py").write_text(PROBE)
        env = dict(os.environ, RESULTS=temp.name, FAIL_CASE=fail_case, PYTEST_PLUGINS="fast_tests_probe")
        env["PYTHONPATH"] = os.pathsep.join(filter(None, (temp.name, env.get("PYTHONPATH"))))
        result = command(*args, env=env)
        passed = []
        for file in folder.glob("*.ids"):
            for line in file.read_text().splitlines():
                duration, case = line.split(" ", 1)
                if case == SLOW_GH:
                    self.assertGreaterEqual(float(duration), 0.250, "The gh timeout ended early")
                passed.append(case)
        return result, passed

    def test_full_run_passes_each_case_once(self):
        expected = self.collection()
        self.assertTrue(expected)
        result, passed = self.probed_run("make", "test")
        self.assertEqual(result.returncode, 0, result.stdout[-1000:])
        self.assertCountEqual(expected, passed)

    def test_failure_reaches_caller(self):
        case = IDS.read_text().splitlines()[0]
        result, _ = self.probed_run("make", "test", fail_case=case)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("fast-tests deliberate failure", result.stdout, result.stdout[-1000:])
        self.assertIn(case.split("::")[-1], result.stdout)

    def test_single_case_runs_alone(self):
        case = IDS.read_text().splitlines()[0]
        result, passed = self.probed_run("uv", "run", "--locked", "pytest", "-q", case)
        self.assertEqual(result.returncode, 0, result.stdout[-1000:])
        self.assertEqual(passed, [case])
