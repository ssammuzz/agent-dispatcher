import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import git

README = (Path(__file__).parent.parent / "README.md").read_text("utf-8")


def run(folder, *arguments):
    command = [sys.executable, "-m", "agent_dispatcher.cli", *arguments]
    return subprocess.run(command, cwd=folder, capture_output=True, text=True)


def test_demo_does_what_the_readme_shows(tmp_path):
    result = run(tmp_path, "demo")
    shown = README.split("```text\n")[1].split("```")[0]

    def lines(text):
        """Without the times. Two agents work at once, so the order can change."""
        return sorted(re.sub(r"^\d\d:\d\d:\d\d ", "", text, flags=re.MULTILINE).split("\n"))

    assert (result.returncode, result.stderr) == (0, "")
    assert lines(result.stdout) == lines(shown)

    folder = tmp_path / "agent-dispatcher-demo"
    names = git(folder / "repository", "ls-tree", "--name-only", "agents").split()
    assert names == ["README.md", "greet.py", "guide.md", "shout.py"]
    report = json.loads(run(folder, "report", "--json").stdout)
    assert [(agent["agent"], agent["attempts"], agent["done"]) for agent in report] == [
        ("coder", 3, 2),
        ("writer", 1, 1),
    ]
    assert "| coder | 3 | 2 (67%) |" in run(folder, "report").stdout

    again = run(tmp_path, "demo")
    assert again.returncode == 2
    assert "already exists" in again.stderr


def test_run_ends_with_1_if_something_is_left(tmp_path):
    run(tmp_path, "demo")
    result = run(tmp_path / "agent-dispatcher-demo", "run")
    assert result.returncode == 1
    assert "- publish: no agent has the skill 'cloud'" in result.stdout


@pytest.mark.parametrize("command", ["run", "report", "dashboard"])
def test_a_missing_file_is_explained(tmp_path, command):
    result = run(tmp_path, command)
    assert result.returncode == 2
    assert result.stderr.startswith("Error: cannot read agents.toml")


def test_init_uses_the_installed_agents(tmp_path, monkeypatch, repository):
    monkeypatch.chdir(repository)
    monkeypatch.setattr("shutil.which", lambda name: name if name != "codex" else None)
    from agent_dispatcher.config import ConfigError, load_config
    from agent_dispatcher.notes import parse_note
    from agent_dispatcher.start import create_files

    note, config = create_files(Path())
    assert [agent.name for agent in load_config(config).agents] == ["claude", "opencode"]
    assert [task.id for task in parse_note(note.read_text("utf-8"))] == ["first-task"]
    with pytest.raises(ConfigError, match="already exists"):
        create_files(Path())


def test_init_without_agents(tmp_path, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: None)
    from agent_dispatcher.config import ConfigError
    from agent_dispatcher.start import create_files

    with pytest.raises(ConfigError, match="none of these programs is installed"):
        create_files(tmp_path)
