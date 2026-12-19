import json
import subprocess
import sys
from pathlib import Path

import pytest

from seshat.cli import main


@pytest.fixture
def command(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=a@example.invalid",
            "commit",
            "--allow-empty",
            "-qm",
            "start",
        ],
        check=True,
    )

    def run(*args, code=0):
        monkeypatch.setattr(sys, "argv", ["seshat", *args])
        assert main() == code
        out = capsys.readouterr()
        return out.out or out.err

    return run


def test_client_scope_and_existing_file(command):
    skill = Path(".agents/skills/seshat/SKILL.md")
    other = Path(".claude/skills/seshat/SKILL.md")
    command("init", "--client", "codex")
    assert skill.is_file() and not other.exists()
    command("init")
    assert skill.read_bytes() == other.read_bytes()
    skill.write_text("local changes")
    command("init", code=1)
    assert skill.read_text() == "local changes"


def test_new_feature(command):
    command("feature", "draft", "hello", "--idea", "Greet a visitor")
    folder = Path("features/hello")
    assert "Greet a visitor" in (folder / "spec.md").read_text()
    command("feature", "draft", "hello", code=1)
    command("feature", "draft", "../foo", code=1)
    command("feature", "baseline", "hello", code=2)
    assert not (folder / "baseline.json").exists()
    (folder / "acceptance.py").write_text("""import unittest
from pathlib import Path
class Acceptance(unittest.TestCase):
    def test_greet(self):
        self.assertTrue(Path('greeting').exists())
""")
    command("feature", "baseline", "hello")
    Path("greeting").touch()
    report = json.loads(command("feature", "diff", "hello", "--json"))
    assert report["improved"] == ["test_greet"]
    assert report["dirty"] is True
    assert "uncommitted changes" in command("feature", "verify", "hello")
    subprocess.run(["git", "add", "."], check=True)
    subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=a@example.invalid", "commit", "-qm", "hello"],
        check=True,
    )
    assert not json.loads(command("feature", "verify", "hello", "--json"))["dirty"]


def test_shared_skill_directory(command):
    Path(".agents").mkdir()
    Path(".claude/skills").mkdir(parents=True)
    Path(".agents/skills").symlink_to("../.claude/skills", target_is_directory=True)
    command("init")
    assert Path(".agents/skills/seshat/SKILL.md").samefile(".claude/skills/seshat/SKILL.md")


def test_no_redirected_writes(command):
    Path(".claude").mkdir()
    Path(".claude/skills").symlink_to("../.git", target_is_directory=True)
    command("init", code=1)
    assert not Path(".git/seshat/SKILL.md").exists()
    assert not Path(".agents").exists()
