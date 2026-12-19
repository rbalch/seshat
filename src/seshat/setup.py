"""Create project-local entry points. Never replace existing work."""

from pathlib import Path

from .repository import _git
from .verification import feature_path

CLIENTS = {"codex": ".agents", "claude": ".claude"}


def install(client: str) -> dict:
    root = Path(_git("rev-parse", "--show-toplevel"))
    content = Path(__file__).with_name("skills").joinpath("seshat", "SKILL.md").read_text()
    targets = [
        root / folder / "skills" / "seshat" / "SKILL.md"
        for key, folder in CLIENTS.items()
        if client in ("both", key)
    ]
    allowed = {root / folder / "skills" / "seshat" / "SKILL.md" for folder in CLIENTS.values()}
    for target in targets:
        # Seshat's own checkout links both clients to the packaged source.
        if target.resolve() == root / "src/seshat/skills/seshat/SKILL.md" and target.is_file():
            continue
        # new-project links .agents/skills to .claude/skills.
        if (
            target.resolve() not in allowed
            or target.is_symlink()
            or (target.exists() and target.read_text() != content)
        ):
            raise ValueError(f"Refusing to overwrite {target}. Review the existing skill first.")
    for target in targets:
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            with target.open("x") as stream:
                stream.write(content)
    return {"message": "Seshat skills ready in " + ", ".join(str(t.relative_to(root)) for t in targets)}


def draft(name: str, idea: str) -> dict:
    folder = feature_path(name)
    if folder.exists():
        raise ValueError(f"Feature directory already exists: {folder}")
    folder.mkdir(parents=True)
    spec = f"""# {name}

{idea.strip() or "Describe the outcome."}

## Examples

Describe what a person can do and how to check it.

## Scope

List the boundaries and the existing behavior to protect.

## Manual review

Identify anything that still needs human judgment.
"""
    script = """import unittest


class Acceptance(unittest.TestCase):
    def test_define_the_outcome(self):
        self.skipTest("Replace the starter check with a real example before recording a baseline.")
"""
    (folder / "spec.md").write_text(spec)
    (folder / "acceptance.py").write_text(script)
    return {
        "message": f"Drafted features/{name}/. Edit the spec and checks, then run seshat feature verify {name}."
    }
