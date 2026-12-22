"""Creates the first files: a demo that works without accounts, or a real start."""

import json
import shutil
import subprocess
import sys
from importlib.resources import as_file, files
from pathlib import Path

from agent_dispatcher.adapters import ADAPTERS
from agent_dispatcher.config import ConfigError

TASKS = """\
# Tasks

- [ ] first-task | Say here what you want | code | p1 | 20000
    Add the details in the lines below, with four spaces at the start.
"""

AGENT = """\

[agents.{name}]
agent = "{name}"
repository = "."
skills = ["code"]
tokens_per_day = 1_000_000
# A task is done when this program ends well. Without it, any change is accepted.
# check = ["npm", "test"]
"""


def create_demo(folder: Path) -> tuple[Path, Path]:
    """Copy the demo to a new folder. Return its note and its configuration."""
    if folder.exists():
        raise ConfigError(f"{folder} already exists: delete it or choose another with --folder")
    with as_file(files("agent_dispatcher") / "demo") as source:
        shutil.copytree(source, folder, ignore=shutil.ignore_patterns("__pycache__"))
    config = folder / "agents.toml"
    # Quoted as JSON, which is also valid in TOML, because Windows paths have backslashes.
    text = config.read_text("utf-8").replace('"PYTHON"', json.dumps(sys.executable))
    config.write_text(text, "utf-8")

    repository = folder / "repository"
    repository.mkdir()
    (repository / "README.md").write_text("The agents of the demo work here.\n", "utf-8")
    identity = ("-c", "user.name=Demo", "-c", "user.email=demo@agent-dispatcher.invalid")
    for arguments in (
        ("init", "--quiet"),
        ("add", "--all"),
        (*identity, "-c", "commit.gpgSign=false", "commit", "--quiet", "--message", "Start"),
    ):
        subprocess.run(["git", *arguments], cwd=repository, check=True)
    return folder / "tasks.md", config


def create_files(folder: Path) -> list[Path]:
    """Write a note and a configuration for the agents installed on this computer."""
    installed = [name for name in ADAPTERS if shutil.which(name)]
    if not installed:
        raise ConfigError(f"none of these programs is installed: {', '.join(ADAPTERS)}")
    contents = {
        folder / "tasks.md": TASKS,
        folder / "agents.toml": "timeout_minutes = 30\nmax_attempts = 3\n"
        + "".join(AGENT.format(name=name) for name in installed),
    }
    for path in contents:
        if path.exists():
            raise ConfigError(f"{path} already exists")
    for path, text in contents.items():
        path.write_text(text, "utf-8")
    return list(contents)
