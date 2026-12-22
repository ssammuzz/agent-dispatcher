"""Runs the real Claude Code, Codex and OpenCode against a server with fixed answers.

It shows that the dispatcher can start them, give them a task, collect their work and read
what they used. It says nothing about how good they are, because no model answers.

They only run when TEST_REAL_PROGRAMS is set, with the versions in docs/adapters.md.
"""

import json
import os

import pytest
from conftest import git
from model_server import ModelServer

from agent_dispatcher.config import load_config
from agent_dispatcher.history import History
from agent_dispatcher.runner import Runner

pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_REAL_PROGRAMS"), reason="TEST_REAL_PROGRAMS is not set"
)

CODEX = """\
model = "fixed"
model_provider = "fixed"
[model_providers.fixed]
name = "fixed"
base_url = "{url}/v1"
wire_api = "responses"
"""


def opencode(url):
    model = {
        "name": "fixed",
        "cost": {"input": 1, "output": 2, "cache_read": 0.1},
        "limit": {"context": 100_000, "output": 4_000},
    }
    provider = {
        "npm": "@ai-sdk/openai-compatible",
        "name": "fixed",
        "options": {"baseURL": f"{url}/v1", "apiKey": "none"},
        "models": {"fixed": model},
    }
    settings = {"model": "fixed/fixed", "small_model": "fixed/fixed", "autoupdate": False}
    return json.dumps(settings | {"provider": {"fixed": provider}})


@pytest.fixture
def server(tmp_path, monkeypatch):
    """The programs get an empty home, so they never see a real account."""
    home = tmp_path / "home"
    (home / ".codex").mkdir(parents=True)
    (home / ".config/opencode").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
        monkeypatch.delenv(name, raising=False)
    # These requests are for this computer. A proxy could send them somewhere else.
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    with ModelServer() as server:
        (home / ".codex/config.toml").write_text(CODEX.format(url=server.url))
        (home / ".config/opencode/opencode.json").write_text(opencode(server.url))
        monkeypatch.setenv("ANTHROPIC_BASE_URL", server.url)
        monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")
        yield server


@pytest.mark.parametrize(
    ("program", "usage"),
    [("claude", (300, 60, 45)), ("codex", (200, 60, 80)), ("opencode", (200, 60, 80))],
)
def test_program_does_a_task(server, repository, tmp_path, program, usage):
    needs = "environment = ['ANTHROPIC_BASE_URL', 'ANTHROPIC_API_KEY']"
    config = tmp_path / "agents.toml"
    config.write_text(
        "timeout_minutes = 2\nmax_attempts = 1\n"
        f"[agents.{program}]\nagent = '{program}'\nrepository = 'repository'\n"
        f"skills = ['code']\ntokens_per_day = 1000\n{needs if program == 'claude' else ''}"
    )
    note = tmp_path / "tasks.md"
    note.write_text("- [ ] hello | Write hello.txt | code | p1 | 100\n")
    said = []
    Runner(note, load_config(config), said.append).run()

    logs = "\n".join(path.read_text() for path in tmp_path.glob(".agent-dispatcher/logs/*/*.log"))
    assert said[-1] == "hello: done", logs
    assert git(repository, "show", "agents:hello.txt") == "hello"
    history = History(tmp_path / ".agent-dispatcher/history.db")
    [attempt] = history.query("SELECT input, cached, output FROM attempts")
    history.close()
    assert tuple(attempt) == usage
