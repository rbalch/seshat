"""Drive Watch in a disposable clone with a local stand-in for gh."""

import json
import os
import re
import subprocess
import tempfile
import time
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

from seshat.watch import Watch

CLI = None
PR = "https://github.com/example/shop/pull/43"
GH = """#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path

home = Path(os.environ["HOME"])
with (home / "calls").open("a") as log:
    print(json.dumps(sys.argv[1:]), file=log)
deadline = time.monotonic() + 5
while (home / "hold").exists() and time.monotonic() < deadline:
    time.sleep(.02)
if (home / "offline").exists():
    sys.exit(1)
data = json.loads((home / "reply").read_text())
fields = sys.argv[sys.argv.index("--json") + 1].split(",")
print(json.dumps({key: data[key] for key in fields if key in data}))
"""


def screen(app):
    return "\n".join(line.text.rstrip() for line in app.screen._compositor.render_strips())


class Acceptance(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        root = self.home / "shop"
        root.mkdir()
        self.enterContext(chdir(root))
        self.enterContext(
            patch.dict(
                os.environ,
                HOME=str(self.home),
                PATH=str(self.home) + os.pathsep + os.environ["PATH"],
                GIT_CONFIG_NOSYSTEM="1",
                NO_COLOR="1",
            )
        )
        gh = self.home / "gh"
        gh.write_text(GH)
        gh.chmod(0o700)
        self.calls = self.home / "calls"
        self.calls.touch()
        self.git("init", "-q", "-b", "epic/shop")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("remote", "add", "origin", "https://github.com/example/shop.git")
        self.git("commit", "--allow-empty", "-qm", "start")
        self.cli("feature create shop --branch epic/shop")
        self.task("S1")
        self.cli("task claim S1 --owner alex")
        self.cli("task submit S1")
        self.cli("task approve S1 --reviewer sam")
        self.git("commit", "--allow-empty", "-qm", "finish")
        self.head = self.git("rev-parse", "HEAD")
        self.cli(f"task integrate S1 --commit {self.head}")
        self.cli(f"feature review shop --pr {PR} --commit {self.head}")
        self.reply("OPEN")
        self.assertTrue(self.record()["awaiting_review"])

    def git(self, *args):
        return subprocess.check_output(["git", *args], text=True, timeout=10).strip()

    def cli(self, command, brief=None):
        text = subprocess.check_output(
            [CLI, *command.split()], input=json.dumps(brief) if brief else "", text=True, timeout=10
        )
        if "--json" in command:
            return json.loads(text)

    def task(self, key):
        self.cli(
            "task create --feature shop --brief -",
            {
                "id": key,
                "title": "Show orders",
                "goal": "List orders",
                "scope": "Shop",
                "checks": ["Read list"],
                "references": ["spec.md"],
                "depends_on": [],
            },
        )

    def record(self):
        return self.cli("tasks --feature shop --json")["features"][0]

    def reply(self, state, *, head=None, url=PR):
        data = {
            "url": url,
            "state": state,
            "headRefOid": head or self.head,
            "mergedAt": "2026-12-21T21:16:53Z" if state == "MERGED" else None,
            "mergeCommit": {"oid": "f" * 40} if state == "MERGED" else None,
        }
        (self.home / "reply").write_text(json.dumps(data))

    async def wait_for(self, pilot, condition, message):
        for _ in range(40):
            if condition():
                return
            await pilot.pause(0.05)
        self.fail(message)

    async def checked(self, pilot):
        await self.wait_for(pilot, lambda: self.calls.stat().st_size, "Watch never called gh")
        args = json.loads(self.calls.read_text().splitlines()[0])
        self.assertEqual(args[:2], ["pr", "view"])
        self.assertIn(PR, args)
        self.assertIn("--json", args)
        fields = args[args.index("--json") + 1].split(",")
        self.assertTrue({"url", "headRefOid"} <= set(fields))
        self.assertTrue({"state", "mergedAt"}.intersection(fields))

    async def test_open_review_and_manual_merge_check(self):
        app = Watch()
        async with app.run_test(size=(112, 30)) as pilot:
            await self.checked(pilot)
            await self.wait_for(pilot, lambda: "Open" in screen(app), "Missing open PR status")
            self.assertIn("[g]", screen(app))
            self.assertIn("NEEDS YOU", screen(app).upper())
            self.reply("MERGED")
            await pilot.press("g")
            await self.wait_for(pilot, lambda: "[g]" not in screen(app), "Review still active after g")
            self.assertNotIn("NEEDS YOU", screen(app).upper())
            self.assertEqual(len(self.calls.read_text().splitlines()), 2)
        self.assertTrue(self.record()["closed"])

    async def test_two_minute_refresh(self):
        # Move both the event loop and Textual forward without a two-minute sleep.
        original = time.monotonic
        offset = 0

        def clock():
            return original() + offset

        self.enterContext(patch("time.monotonic", clock))
        self.enterContext(patch("textual._time.get_time", clock))
        app = Watch()
        async with app.run_test() as pilot:
            await self.checked(pilot)
            await self.wait_for(pilot, lambda: "Open" in screen(app), "Missing open PR status")
            self.reply("MERGED")
            offset = 115
            await pilot.pause(1.2)
            self.assertEqual(len(self.calls.read_text().splitlines()), 1)
            offset = 121
            await self.wait_for(pilot, lambda: "Merged" in screen(app), "Missed the two-minute check")
            self.assertEqual(len(self.calls.read_text().splitlines()), 2)
        self.assertTrue(self.record()["closed"])

    async def test_startup_recognizes_squash_merge(self):
        self.reply("MERGED")
        app = Watch()
        async with app.run_test() as pilot:
            await self.checked(pilot)
            await self.wait_for(pilot, lambda: "Merged" in screen(app), "Missing merge in history")
            self.assertIn("#43", screen(app))
        record = self.record()
        self.assertTrue(record["closed"])
        self.assertEqual(record["pr"], PR)
        self.assertEqual(record["review_commit"], self.head)

    async def rejected(self, reason):
        app = Watch()
        async with app.run_test() as pilot:
            await self.checked(pilot)
            await self.wait_for(pilot, lambda: reason.search(screen(app)), "Missing reason to keep tracking")
            self.assertIn("[g]", screen(app))
        self.assertTrue(self.record()["awaiting_review"])

    async def test_changed_head_stays_open(self):
        self.reply("MERGED", head="a" * 40)
        await self.rejected(re.compile("changed|differ|mismatch", re.IGNORECASE))

    async def test_closed_without_merge_stays_open(self):
        self.reply("CLOSED")
        await self.rejected(re.compile("closed|unmerged", re.IGNORECASE))

    async def test_wrong_pr_cannot_close_tracking(self):
        self.reply("MERGED", url=PR + "0")
        await self.rejected(re.compile("failed|mismatch|wrong|invalid|unexpected", re.IGNORECASE))

    async def test_offline_stays_open(self):
        (self.home / "offline").touch()
        await self.rejected(re.compile("failed|offline|unavailable|cannot check", re.IGNORECASE))

    async def test_late_reply_cannot_close_follow_up(self):
        self.reply("MERGED")
        hold = self.home / "hold"
        hold.touch()
        app = Watch()
        async with app.run_test() as pilot:
            try:
                await self.checked(pilot)
                await pilot.press("g")
                self.task("S2")
            finally:
                hold.unlink(missing_ok=True)
            await self.wait_for(pilot, lambda: "S2" in screen(app), "Follow-up task did not appear")
            self.assertEqual(len(self.calls.read_text().splitlines()), 1)
        self.assertFalse(self.record()["closed"])

    async def test_peach_shortcuts_at_sixty_columns(self):
        app = Watch("shop")
        async with app.run_test(size=(60, 24)) as pilot:
            await pilot.pause()
            for key in ("[↑↓]", "[Enter]", "[h]", "[a]", "[g]", "[q]"):
                self.assertIn(key, screen(app))
            await pilot.press("a")
            self.assertNotIn("[a]", screen(app))
            await pilot.press("enter")
            self.assertIn("[Enter] back", screen(app))
            await pilot.press("enter", "h")
            self.assertIn("[h] live", screen(app))

    async def test_filter_hides_review_from_checks(self):
        self.reply("MERGED")
        app = Watch("other")
        async with app.run_test() as pilot:
            await pilot.pause(0.25)
            self.assertEqual(self.calls.read_text(), "")
            self.assertNotIn("[g]", screen(app))
            await pilot.press("a")
            await self.checked(pilot)
            await self.wait_for(pilot, lambda: "Merged" in screen(app), "Missed newly visible review")

    def test_snapshots_stay_local(self):
        self.reply("MERGED")
        self.assertEqual(self.cli("watch --json"), self.cli("progress --json"))
        self.cli("next --json")
        self.assertTrue(self.record()["awaiting_review"])
        self.assertEqual(self.calls.read_text(), "")
