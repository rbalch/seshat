"""Clone-local task records. Each command sees one SQLite snapshot."""

import json
import sqlite3
from argparse import Namespace
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from . import progress
from .repository import common_dir
from .workflow import BRIEF_FIELDS, STATE_FIELDS, execute, stage, validate_store

DB = "tasks.sqlite3"


def _load(db: sqlite3.Connection) -> dict:
    # Keep views read-only. Upgrade the original schema inside the first write transaction.
    columns = [row[1] for row in db.execute("PRAGMA table_info(features)")]
    legacy = columns == ["name", "branch", "closed"]
    features = {}
    review = "NULL, NULL" if legacy else "pr, review_commit"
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
    if "pr" not in {row[1] for row in db.execute("PRAGMA table_info(features)")}:
        db.execute("ALTER TABLE features ADD COLUMN pr TEXT")
        db.execute("ALTER TABLE features ADD COLUMN review_commit TEXT")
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


@contextmanager
def transaction(*, reading: bool, create: bool = False, timeout: float = 5):
    folder = common_dir() / "seshat"
    if not folder.exists():
        if not create:
            yield None, {}
            return
        _initialize(folder)
    path = folder / DB
    if not path.is_file():
        raise ValueError(f"Missing task database at {path}")
    mode = "ro" if reading else "rw"
    with closing(sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True, timeout=timeout)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        # Reserve the writer slot before reading state or checking a claim.
        db.execute("BEGIN" if reading else "BEGIN IMMEDIATE")
        try:
            features = _load(db)
        except (ValueError, TypeError, sqlite3.Error, RecursionError) as exc:
            raise ValueError(f"Invalid task database at {path}: {exc}") from exc
        yield db, features


def run(args: Namespace) -> dict:
    reading = args.group == "tasks" or args.action == "show"
    create = args.group == "feature" and args.action == "create"
    with transaction(reading=reading, create=create) as (db, features):
        if reading or db is None:
            return execute(features, args)
        before = {
            key: stage(feature["tasks"], task)
            for feature in features.values()
            for key, task in feature["tasks"].items()
        }
        result = execute(features, args)
        _save(db, features)
        if args.group == "task":
            key = args.brief["id"] if args.action == "create" else args.id
            feature = next(f for f in features.values() if key in f["tasks"])
            progress.record_task(db, feature, key, before, args)
        elif args.action == "decision":
            progress.decision(db, args)
        elif args.action == "review":
            feature = features[args.name]
            progress.event(db, args.name, "review", pr=feature["pr"], commit=feature["review_commit"])
        return result


def close_review(review):
    """Check the original handoff and apply the usual close rules under one write lock."""
    with transaction(reading=False, timeout=0) as (db, features):
        feature = features.get(review.name)
        if (
            not feature
            or feature["closed"]
            or feature["branch"] != review.branch
            or feature["review_commit"] != review.head
            or feature["pr"] != review.url
            or progress.review_sequence(db, review.name) != review.sequence
        ):
            return False
        execute(features, Namespace(group="feature", action="close", name=review.name, merged_pr=review.url))
        _save(db, features)
        return True
