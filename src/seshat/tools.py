"""Project commands live in the worktree. Only their totals live in the clone."""

import sqlite3
import subprocess
import tomllib
from contextlib import closing
from pathlib import Path

from .repository import _git, common_dir
from .workflow import _identifier, _strings, _text


def root() -> Path:
    return Path(_git("rev-parse", "--show-toplevel"))


def directory(base: Path, *parts: str) -> Path:
    for part in parts:
        base /= part
        if base.is_symlink() or (base.exists() and not base.is_dir()):
            raise ValueError(f"Expected a directory at {base}")
    return base


def _manifest(base: Path, name: str) -> dict:
    try:
        _identifier(name, "tool name")
        path = directory(base, ".seshat", "tools", name) / "tool.toml"
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Expected a regular file at {path}")
        with path.open("rb") as stream:
            data = tomllib.load(stream)
        _strings(data.get("command"), "command")
        return {
            "name": name,
            "description": _text(data.get("description"), "description"),
            "when": _text(data.get("when"), "when"),
            "command": data["command"],
        }
    except (ValueError, OSError, RecursionError) as exc:
        raise ValueError(f"Tool {name!r}: {exc}") from exc


def catalog() -> list[dict]:
    base = root()
    folder = directory(base, ".seshat", "tools")
    rows = []
    if folder.exists():
        for path in sorted(folder.iterdir()):
            if path.is_symlink() or path.is_dir():
                tool = _manifest(base, path.name)
                rows.append({field: tool[field] for field in ("name", "description", "when")})
    return rows


def _database() -> Path:
    # The task store owns the entire seshat/ directory, including its creation.
    path = common_dir() / "seshat-tools.sqlite3"
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(f"Expected a regular file at {path}")
    return path


def show(name: str) -> dict:
    tool = _manifest(root(), name)
    path = _database()
    passed, failed = 0, 0
    if path.exists():
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute("SELECT passed, failed FROM runs WHERE name = ?", (name,)).fetchone()
            if row:
                if any(not isinstance(count, int) or count < 0 for count in row):
                    raise ValueError(f"Invalid run counts for tool {name!r}")
                passed, failed = row
    return tool | {"runs": {"passed": passed, "failed": failed}}


def _count(name: str, code: int) -> None:
    with closing(sqlite3.connect(_database())) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS runs(name TEXT PRIMARY KEY, passed INTEGER, failed INTEGER)")
        db.execute(
            """INSERT INTO runs VALUES (?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET passed=passed+excluded.passed, failed=failed+excluded.failed
            WHERE typeof(passed) = 'integer' AND passed >= 0
              AND typeof(failed) = 'integer' AND failed >= 0""",
            (name, code == 0, code != 0),
        )


def run(name: str, arguments: list[str]) -> int:
    base = root()
    command = _manifest(base, name)["command"]
    try:
        code = subprocess.run([*command, *arguments], cwd=base, check=False).returncode
    except OSError as exc:
        raise ValueError(f"Could not launch tool {name!r}: {exc}") from exc
    try:
        _count(name, code)
    except (OSError, ValueError, sqlite3.Error, subprocess.TimeoutExpired):
        # A bookkeeping failure must not change the command's streams or exit status.
        pass
    return code if code >= 0 else 128 - code
