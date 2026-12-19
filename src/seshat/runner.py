"""Run trusted unittest specifications in an isolated interpreter, not a sandbox."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


def _suite(module, name):
    cls = getattr(module, name, None)
    if not isinstance(cls, type) or not issubclass(cls, unittest.TestCase):
        raise TypeError(f"Expected class {name}(unittest.TestCase)")
    cases = list(unittest.TestLoader().loadTestsFromTestCase(cls))
    if not cases:
        raise ValueError(f"No checks in {name}")
    result = unittest.TestResult()
    unittest.TestSuite(cases).run(result)
    if result.errors:
        raise ValueError(f"{name} error: {result.errors[0][1]}")
    if result.testsRun != len(cases):
        raise ValueError(f"{name} did not run every check: {result.errors or result.skipped}")
    statuses = {c.id().split(".")[-1]: "passed" for c in cases}
    evidence = {}
    for case, reason in result.skipped:
        key = getattr(case, "test_case", case).id().split(".")[-1]
        statuses[key] = "blocked"
        evidence[key] = reason or "skipped"
    for case, reason in result.failures:
        key = getattr(case, "test_case", case).id().split(".")[-1]
        if key not in statuses:
            raise ValueError(f"{name} setup or cleanup failed: {reason}")
        statuses[key] = "failed"
        evidence[key] = reason.strip()[-2000:]
    if result.expectedFailures or result.unexpectedSuccesses:
        raise ValueError("Use ordinary assertions or explicit skips instead of expectedFailure")
    return statuses, evidence


def _worker(script, cli):
    spec = importlib.util.spec_from_file_location("acceptance", script)
    module = importlib.util.module_from_spec(spec)
    sys.path[:0] = [str(Path(script).parent), str(Path.cwd())]
    sys.modules[spec.name] = module
    # Bypass stale local bytecode even when a source edit keeps its size and mtime.
    sys.pycache_prefix = str(Path(sys.argv[3]).parent / "pycache")
    spec.loader.exec_module(module)
    module.CLI = cli
    if hasattr(module, "FixtureCheck"):
        fixture, notes = _suite(module, "FixtureCheck")
        if set(fixture.values()) != {"passed"}:
            raise ValueError(f"Fixture failed: {notes}")
    statuses, evidence = _suite(module, "Acceptance")
    return {"scenarios": statuses, "evidence": evidence}


def run_suite(root: Path, script: Path, cli: Path, timeout: int = 300) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp) / "report.json"
        # Keep the report separate from prints and subprocess output from the suite.
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        cmd = [sys.executable, "-I", "-B", __file__, str(script), str(cli), str(output)]
        with tempfile.TemporaryFile() as log:
            child = subprocess.Popen(
                cmd,
                cwd=root,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                env=env,
                start_new_session=True,
            )
            try:
                child.wait(timeout=timeout)
            except subprocess.TimeoutExpired as exc:
                if os.name == "posix":
                    import signal

                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                else:
                    child.kill()
                child.wait()
                raise ValueError(f"Checks exceeded {timeout}s") from exc
            if child.returncode or not output.is_file():
                log.seek(max(0, log.tell() - 2000))
                raise ValueError("Check runner failed: " + log.read().decode(errors="replace").strip())
        return json.loads(output.read_text())


if __name__ == "__main__":
    Path(sys.argv[3]).write_text(json.dumps(_worker(sys.argv[1], sys.argv[2])))
