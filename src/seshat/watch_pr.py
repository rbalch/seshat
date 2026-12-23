"""GitHub checks for the interactive dashboard only."""

import asyncio
import json
import os
from contextlib import suppress
from dataclasses import dataclass

from textual.worker import Worker

from .workflow import COMMIT_ID

INTERVAL = 120
TIMEOUT = 15
FAILED = "Check failed"


@dataclass(frozen=True)
class Review:
    name: str
    branch: str
    url: str
    head: str
    sequence: int | None

    @classmethod
    def from_feature(cls, feature):
        return cls(
            feature["name"], feature["branch"], feature["pr"], feature["review_commit"], feature["review_seq"]
        )


@dataclass
class Check:
    outcome: str | None = None
    checked: float | None = None
    worker: Worker | None = None

    def remaining(self, now):
        return max(0, INTERVAL - int(now - self.checked)) if self.checked is not None else 0


def outcome(review, reply):
    if not isinstance(reply, dict) or reply.get("url") != review.url:
        return FAILED
    head = reply.get("headRefOid")
    if not isinstance(head, str) or not COMMIT_ID.fullmatch(head):
        return FAILED
    match reply.get("state"):
        case "OPEN":
            return "Open"
        case "CLOSED":
            return "Closed unmerged"
        case "MERGED":
            return "Merged" if head == review.head else "Head changed"
        case _:
            return FAILED


async def check_pr(review):
    try:
        process = await asyncio.create_subprocess_exec(
            "gh",
            "pr",
            "view",
            review.url,
            "--json",
            "url,state,headRefOid",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env={**os.environ, "GH_PROMPT_DISABLED": "1"},
        )
        try:
            async with asyncio.timeout(TIMEOUT):
                stdout, _ = await process.communicate()
        finally:
            # Textual cancels workers on exit. Don't leave gh running after quit or timeout.
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    process.kill()
                await process.wait()
        if process.returncode:
            return FAILED
        return outcome(review, json.loads(stdout))
    except (OSError, ValueError, RecursionError):
        return FAILED
