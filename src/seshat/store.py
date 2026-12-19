"""Clone-local task records. Each command sees one SQLite snapshot."""

import json
import sqlite3
from argparse import Namespace
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from .repository import common_dir
from .workflow import BRIEF_FIELDS, STATE_FIELDS, execute, validate_store

DB = "tasks.sqlite3"


def _load(db: sqlite3.Connection, *, reading: bool) -> dict:
    # Keep views read-only. Upgrade the original schema inside the first write transaction.
    columns = [row[1] for row in db.execute("PRAGMA table_info(features)")]
    legacy = columns == ["name", "branch", "closed"]
    if legacy and not reading:
        db.execute("ALTER TABLE features ADD COLUMN pr TEXT")
        db.execute("ALTER TABLE features ADD COLUMN review_commit TEXT")
    features = {}
    review = "NULL, NULL" if legacy and reading else "pr, review_commit"
    for name, branch, closed, pr, commit in db.execute(
        f"SELECT name, branch, closed, {review} FROM features"
    ):
        if closed not in (0, 1):
            raise ValueError(f"Invalid closure flag for {name}")
        features[name] = {
            "name": name,
            "branch": branch,
            "closed": bool(closed),
            "pr": pr,
            "review_commit": commit,
            "tasks": {},
        }
    for key, name, brief, state in db.execute("SELECT id, feature, brief, state FROM tasks"):
        inputs, progress = json.loads(brief), json.loads(state)
        if name not in features or not isinstance(inputs, dict) or not isinstance(progress, dict):
            raise ValueError(f"Malformed task {key}")
        if inputs.keys() != BRIEF_FIELDS or progress.keys() != STATE_FIELDS:
            raise ValueError(f"Incomplete task {key}")
        features[name]["tasks"][key] = inputs | progress
    validate_store(features)
    return features


def _save(db: sqlite3.Connection, features: dict) -> None:
    validate_store(features)
    for name, feature in features.items():
        db.execute(
            """INSERT INTO features (name, branch, closed, pr, review_commit)
            VALUES (:name, :branch, :closed, :pr, :review_commit)
            ON CONFLICT(name) DO UPDATE SET closed=excluded.closed, pr=excluded.pr,
                review_commit=excluded.review_commit
            WHERE closed != excluded.closed OR pr IS NOT excluded.pr
                OR review_commit IS NOT excluded.review_commit""",
            feature,
        )
        for key, task in feature["tasks"].items():
            brief = json.dumps({k: task[k] for k in BRIEF_FIELDS}, sort_keys=True)
            state = json.dumps({k: task[k] for k in STATE_FIELDS}, sort_keys=True)
            db.execute(
                """INSERT INTO tasks VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET brief=excluded.brief, state=excluded.state
                WHERE brief != excluded.brief OR state != excluded.state""",
                (key, name, brief, state),
            )


def _initialize(folder: Path) -> None:
    # Publish only a complete store, even if two features start at once.
    with TemporaryDirectory(dir=folder.parent) as temp:
        staging = Path(temp) / "new"
        staging.mkdir(mode=0o700)
        with closing(sqlite3.connect(staging / DB)) as db:
            db.executescript("""
                CREATE TABLE features(name TEXT PRIMARY KEY, branch TEXT NOT NULL, closed INTEGER NOT NULL,
                                      pr TEXT, review_commit TEXT);
                CREATE TABLE tasks(id TEXT PRIMARY KEY, feature TEXT NOT NULL REFERENCES features(name),
                                   brief TEXT NOT NULL, state TEXT NOT NULL);
            """)
        try:
            staging.rename(folder)
        except OSError:
            if not (folder / DB).is_file():
                raise


def run(args: Namespace) -> dict:
    folder = common_dir() / "seshat"
    if not folder.exists():
        if args.group != "feature" or args.action != "create":
            return execute({}, args)
        _initialize(folder)
    path = folder / DB
    if not path.is_file():
        raise ValueError(f"Missing task database at {path}")
    reading = args.group == "tasks" or args.action == "show"
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        # Reserve the writer slot before reading state or checking a claim.
        db.execute("BEGIN" if reading else "BEGIN IMMEDIATE")
        try:
            features = _load(db, reading=reading)
        except (ValueError, TypeError, sqlite3.Error, RecursionError) as exc:
            raise ValueError(f"Invalid task database at {path}: {exc}") from exc
        result = execute(features, args)
        if not reading:
            _save(db, features)
        return result
