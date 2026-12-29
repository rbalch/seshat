"""Command line entry point for Seshat."""

import argparse
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

from .setup import draft, install
from .store import run

TOOLS = {"tool", "retro"}
LEDGER = {"finding", "findings", "control"}


class CommandParser(argparse.ArgumentParser):
    def error(self, message):
        if (
            "--json" in sys.argv
            and sys.argv[1:3] != ["tool", "run"]
            and sys.argv[1] in LEDGER | TOOLS | {"feature", "next", "progress", "watch"}
        ):
            print(json.dumps({"error": message}))
            self.exit(2)
        super().error(message)


def parser() -> argparse.ArgumentParser:
    root = CommandParser(prog="seshat", description="Plan tasks and verify features across Git worktrees.")
    groups = root.add_subparsers(dest="group", required=True)
    init = groups.add_parser("init", help="Add the Seshat skill to this Git project")
    init.add_argument("--client", choices=["both", "codex", "claude"], default="both")
    upcoming = groups.add_parser("next", help="List next actions without claiming tasks")
    upcoming.add_argument("--feature")
    upcoming.add_argument("--json", action="store_true")
    tool = groups.add_parser("tool", help="Use a project tool or record a procedure").add_subparsers(
        dest="action", required=True
    )
    catalog = tool.add_parser("list", help="List this worktree's tools")
    show = tool.add_parser("show", help="Show the command and local run counts")
    show.add_argument("name")
    launch = tool.add_parser(
        "run", help="Run a trusted project tool", usage="seshat tool run NAME [-- ARG ...]"
    )
    launch.add_argument("name")
    observe = tool.add_parser("observe", help="Read one JSON observation from stdin")
    observe.add_argument("--brief", choices=["-"], required=True)
    correction = tool.add_parser("dismiss", help="Exclude an observation and keep its history")
    correction.add_argument("id")
    correction.add_argument("--reason", required=True)
    retro = groups.add_parser("retro", help="Review repeated procedures by activity")
    for command in (catalog, show, observe, correction, retro):
        command.add_argument("--json", action="store_true")
    findings = groups.add_parser("findings", help="List review findings by rule")
    finding = groups.add_parser("finding", help="Record or dismiss a review finding").add_subparsers(
        dest="action", required=True
    )
    record = finding.add_parser("record", help="Read one JSON finding from stdin")
    record.add_argument("--brief", choices=["-"], required=True)
    dismiss = finding.add_parser("dismiss", help="Mark a finding as a false alarm")
    dismiss.add_argument("id")
    dismiss.add_argument("--reason", required=True)
    control = groups.add_parser("control", help="Check a project rule").add_subparsers(
        dest="action", required=True
    )
    proof = control.add_parser("verify", help="Run both proof examples in a trusted checkout")
    proof.add_argument("rule")
    for command in (findings, record, dismiss, proof):
        command.add_argument("--json", action="store_true")
    for name, description in (
        ("progress", "Show local updates, decisions and the last checks"),
        ("watch", "Follow progress and check reviews on GitHub"),
    ):
        view = groups.add_parser(name, help=description)
        view.add_argument("--feature")
        view.add_argument("--json", action="store_true", help="Print one progress snapshot and exit")
    tasks = groups.add_parser("tasks", help="Show open tasks and approved specs")
    tasks.add_argument("--feature", help="Select one feature, including a closed one")
    tasks.add_argument("--all", action="store_true", help="Include completed and closed features")
    tasks.add_argument("--json", action="store_true")

    features = groups.add_parser("feature", help="Manage an epic and its review").add_subparsers(
        dest="action", required=True
    )
    start = features.add_parser("start", help="Create an epic branch or resume local work")
    start.add_argument("name")
    start.add_argument("--json", action="store_true")
    report = features.add_parser("report", help="Prepare Markdown or JSON evidence from the epic branch")
    report.add_argument("name")
    report.add_argument("--json", action="store_true")
    starter = features.add_parser("draft", help="Create a new spec and starter check")
    starter.add_argument("name")
    starter.add_argument("--idea", default="")
    register = features.add_parser("create", help="Register an existing local branch")
    register.add_argument("name")
    register.add_argument("--branch", required=True)
    review = features.add_parser("review", help="Record a published PR and its head locally")
    review.add_argument("--pr", required=True, metavar="URL")
    review.add_argument("--commit", required=True, metavar="SHA")
    close = features.add_parser("close", help="Hide a finished feature")
    close.add_argument("--merged-pr", metavar="URL", help="Confirm the linked PR merged at its reviewed head")
    reopen = features.add_parser("reopen", help="Restore a feature closed before PR tracking")
    decision = features.add_parser("decision", help="Request or resolve a decision")
    decision.add_argument("--id", required=True)
    mode = decision.add_mutually_exclusive_group(required=True)
    mode.add_argument("--request", metavar="TEXT")
    mode.add_argument("--resolve", action="store_true")
    decision.add_argument("--answer", metavar="TEXT")
    for command in (review, close, reopen, decision):
        command.add_argument("name")
        command.add_argument("--json", action="store_true")

    for action, description in {
        "verify": "Run trusted acceptance checks in the working tree",
        "baseline": "Run checks and save the starting outcomes once",
        "diff": "Compare the current run with the saved starting outcomes",
    }.items():
        check = features.add_parser(action, help=description)
        check.add_argument("name")
        check.add_argument("--json", action="store_true")

    task = groups.add_parser("task", help="Manage a task").add_subparsers(dest="action", required=True)
    create = task.add_parser("create", help="Read one JSON brief from stdin")
    create.add_argument("--feature", required=True)
    create.add_argument("--brief", choices=["-"], required=True)
    for action, options in {
        "show": (),
        "claim": ("owner",),
        "update": ("owner", "message"),
        "submit": (),
        "reject": ("reviewer", "reason"),
        "approve": ("reviewer",),
        "integrate": ("commit",),
        "reassign": ("owner", "reason"),
        "cancel": ("reason",),
        "dependencies": (),
    }.items():
        command = task.add_parser(action)
        command.add_argument("id")
        for option in options:
            command.add_argument("--" + option, required=True)
        if action == "show":
            command.add_argument("--json", action="store_true")
        if action == "dependencies":
            edit = command.add_mutually_exclusive_group(required=True)
            edit.add_argument("--replace", nargs=2, metavar=("OLD", "NEW"))
            edit.add_argument("--remove", metavar="ID")
    return root


def verification_command(args: argparse.Namespace) -> int:
    from .verification import measure

    try:
        result, code = measure(args.action, args.name, Path(sys.argv[0]).absolute())
    except (ValueError, OSError, subprocess.TimeoutExpired, RecursionError) as exc:
        if args.json:
            print(json.dumps({"error": str(exc)}))
        else:
            print(f"seshat: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result))
    else:
        from rich.console import Console

        from .display import verification

        verification(result, args.action, Console(highlight=False))
    return code


def ledger_command(args: argparse.Namespace) -> tuple[dict, int]:
    from . import ledger
    from .controls import verify

    if args.group == "findings":
        return {"rules": ledger.findings()}, 0
    if args.group == "control":
        return verify(args.rule)
    if args.action == "record":
        return ledger.record(json.load(sys.stdin)), 0
    return ledger.dismiss(args.id, args.reason), 0


def tool_command(args: argparse.Namespace) -> dict:
    from . import observations, tools

    if args.group == "retro":
        return observations.retro()
    if args.action == "list":
        return {"tools": tools.catalog()}
    if args.action == "show":
        return tools.show(args.name)
    if args.action == "observe":
        return observations.observe(json.load(sys.stdin))
    return observations.dismiss(args.id, args.reason)


def main() -> int:
    argv = sys.argv[1:]
    forwarded = []
    if argv[:2] == ["tool", "run"] and "--" in argv:
        # Keep even --help, --json and further separators out of our parser.
        separator = argv.index("--")
        argv, forwarded = argv[:separator], argv[separator + 1 :]
    args = parser().parse_args(argv)
    if args.group == "watch" and not args.json:
        from .watch import Watch

        Watch(args.feature).run()
        return 0
    if args.group in LEDGER | {"next"} or (args.group == "feature" and args.action in {"start", "report"}):
        from .orchestration import markdown, next_actions, report, start

        try:
            code = 0
            if args.group in LEDGER:
                result, code = ledger_command(args)
            elif args.group == "next":
                result = next_actions(args.feature)
                if "error" in result:
                    code = 2
            elif args.action == "report":
                result, code = report(args.name, Path(sys.argv[0]).absolute())
            else:
                result = start(args.name)
        except (ValueError, OSError, sqlite3.Error, subprocess.TimeoutExpired, RecursionError) as exc:
            error = {"error": str(exc)}
            if args.group == "control":
                error.update(rule=args.rule, passed=False)
            elif args.group == "feature" and args.action == "report":
                error.update(ready=False, reasons=[str(exc)])
            if args.json:
                print(json.dumps(error))
            else:
                print(f"seshat: {exc}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(result))
        elif "ready" in result:
            print(markdown(result))
        else:
            from rich.console import Console

            from .display import handoff, ledger_view

            render = ledger_view if args.group in LEDGER else handoff
            render(result, Console(highlight=False))
        return code
    if args.group == "feature" and args.action in {"verify", "baseline", "diff"}:
        return verification_command(args)
    try:
        if args.group == "task" and args.action == "create":
            args.brief = json.load(sys.stdin)
        if args.group == "tool" and args.action == "run":
            from . import tools

            return tools.run(args.name, forwarded)
        if args.group in TOOLS:
            result = tool_command(args)
        elif args.group in {"progress", "watch"}:
            from .orchestration import progress_view

            result = progress_view(args.feature)
        elif args.group == "tasks":
            from .orchestration import task_view

            result = task_view(args.feature, history=args.all or args.feature is not None)
        elif args.group == "init":
            result = install(args.client)
        elif args.group == "feature" and args.action == "draft":
            result = draft(args.name, args.idea)
        else:
            result = run(args)
    except (ValueError, OSError, sqlite3.Error, subprocess.TimeoutExpired, RecursionError) as exc:
        if args.group in TOOLS | {"feature", "tasks", "progress", "watch"} and getattr(args, "json", False):
            print(json.dumps({"error": str(exc)}))
        else:
            print(f"seshat: {exc}", file=sys.stderr)
        return 1
    if getattr(args, "json", False):
        print(json.dumps(result, separators=(",", ":")))
    elif "message" in result:
        print(result["message"])
    else:
        from rich.console import Console

        from .display import dashboard, detail, progress, tool_view

        render = {
            "tasks": dashboard,
            "task": detail,
            "progress": progress,
            "tool": tool_view,
            "retro": tool_view,
        }[args.group]
        render(result, Console(highlight=False))
    return 1 if "error" in result else 0
