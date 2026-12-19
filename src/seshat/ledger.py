"""Git-backed review records. Reads never import project code or change the checkout."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from .repository import _git
from .verification import _save
from .workflow import _identifier, _strings, _text

FINDING = {"feature", "rule", "occurrence", "kind", "evidence", "correction"}
KINDS = {"checkable", "covered", "policy", "advisory"}


def _folder(section):
    base = Path(_git("rev-parse", "--show-toplevel")) / "ledger"
    folder = base / section
    for path in (base, folder):
        if path.is_symlink() or (path.exists() and not path.is_dir()):
            raise ValueError(f"Expected a ledger directory at {path}")
    return folder


def _parse(key, content):
    try:
        row = json.loads(content)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"Invalid JSON in {key}.json") from exc
    if not isinstance(row, dict):
        raise ValueError(f"Expected an object in {key}.json")  # noqa: TRY004 - corrupt file contents
    return row


def _read(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a regular ledger file at {path}")
    return _parse(path.stem, path.read_bytes())


def _records(section, revision):
    if revision is None:
        folder = _folder(section)
        for path in sorted(folder.glob("*.json")):
            yield path.stem, _read(path)
        return

    # Pin both names and contents to the supplied tree, even from a subdirectory.
    prefix = Path("ledger") / section
    entries = _git("ls-tree", "-rz", "--full-tree", revision, "--", "ledger")
    for entry in entries.split("\0"):
        if not entry:
            continue
        header, name = entry.split("\t", 1)
        path = Path(name)
        if path in (Path("ledger"), prefix):
            raise ValueError(f"Expected a ledger directory at {path}")
        if path.parent != prefix or path.suffix != ".json":
            continue
        mode, _, blob = header.split()
        if mode not in ("100644", "100755"):
            raise ValueError(f"Expected a regular ledger file at {path}")
        yield path.stem, _parse(path.stem, _git("cat-file", "blob", blob))


def _validate_finding(row, key=None):
    allowed = FINDING | {"source"}
    if key is not None:
        allowed |= {"id", "dismissed"}
        _identifier(key, "finding ID")
        if row.get("id") != key:
            raise ValueError(f"Finding ID must match {key}.json")
    if not isinstance(row, dict) or not FINDING <= row.keys() <= allowed:
        raise ValueError("Expected finding fields " + ", ".join(sorted(FINDING)) + " and optional source")
    for field, value in row.items():
        _text(value, field)
    _identifier(row["feature"], "feature")
    _identifier(row["rule"], "rule")
    if row["kind"] not in KINDS:
        raise ValueError("Unknown finding kind")
    if row["kind"] in {"checkable", "covered"} and "source" not in row:
        raise ValueError(f"{row['kind']} findings need a source")


def record(data):
    _validate_finding(data)
    row = dict(data, id=uuid4().hex)
    folder = _folder("findings")
    folder.mkdir(parents=True, exist_ok=True)
    _save(folder / f"{row['id']}.json", row)
    return row


def dismiss(key, reason):
    _identifier(key, "finding ID")
    _text(reason, "dismissal reason")
    path = _folder("findings") / f"{key}.json"
    row = _read(path)
    _validate_finding(row, key)
    if "dismissed" in row:
        raise ValueError(f"Finding {key} already has a dismissal reason")
    row["dismissed"] = reason
    with TemporaryDirectory(dir=path.parent) as temp:
        candidate = Path(temp) / "finding"
        candidate.write_text(json.dumps(row, indent=2) + "\n")
        candidate.replace(path)
    return row


def findings(revision=None):
    rules = {}
    for key, row in _records("findings", revision):
        try:
            _validate_finding(row, key)
        except ValueError as exc:
            raise ValueError(f"Finding {key} for rule {row.get('rule')}: {exc}") from exc
        rules.setdefault(row["rule"], []).append(row)
    return {
        rule: {
            "count": len(
                {r["occurrence"] for r in rows if r["kind"] == "checkable" and "dismissed" not in r}
            ),
            "false_alarms": sum("dismissed" in r for r in rows),
            "findings": rows,
        }
        for rule, rows in sorted(rules.items())
    }


def controls(revision=None):
    result = {}
    for rule, row in _records("controls", revision):
        try:
            _identifier(rule, "rule")
            if row.get("rule") != rule:
                raise ValueError("Rule must match the file name")
            for field in ("source", "decision", "target", "proof"):
                _text(row.get(field), field)
            proof = Path(row["proof"])
            if proof.is_absolute() or ".." in proof.parts:
                raise ValueError("Expected a repository-relative proof path")
            _strings(row.get("findings"), "findings")
        except ValueError as exc:
            raise ValueError(f"Control {rule}: {exc}") from exc
        result[rule] = row
    return result


def validate_control(rule, control, findings):
    """Require three distinct mistakes. A later repair can also cite a covered finding."""
    linked = control["findings"]
    if len(linked) != len(set(linked)):
        raise ValueError(f"Control {rule} lists a finding more than once")
    by_id = {row["id"]: row for row in findings if row["rule"] == rule and "dismissed" not in row}
    occurrences = set()
    for key in linked:
        row = by_id.get(key)
        if not row or row["kind"] not in {"checkable", "covered"}:
            raise ValueError(f"Invalid finding {key} for control {rule}")
        if row["kind"] == "checkable":
            occurrences.add(row["occurrence"])
    if len(occurrences) < 3:
        raise ValueError(f"Control {rule} needs three distinct checkable occurrences")
