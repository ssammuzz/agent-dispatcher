import json
import os
import sys

import pytest
from conftest import commit, git

from agent_dispatcher.adapters import ADAPTERS, CUSTOM
from agent_dispatcher.config import ConfigError, load_config

PYTHON = json.dumps(sys.executable)
AGENT = f"""
[agents.ada]
command = [{PYTHON}, '-V']
repository = 'repository'
skills = ['python']
tokens_per_day = 1000
"""


@pytest.fixture
def load(repository, tmp_path):
    def load(text):
        path = tmp_path / "agents.toml"
        path.write_text(text, "utf-8")
        return load_config(path)

    return load


def test_paths_start_at_the_file_and_the_rest_has_defaults(load, repository, tmp_path):
    config = load(AGENT)
    [ada] = config.agents
    assert ada.repository == repository.resolve()
    assert config.state == tmp_path.resolve() / ".agent-dispatcher"
    assert (config.timeout, config.max_attempts, config.branch) == (1800, 3, "agents")
    assert (ada.adapter, ada.workers, ada.check, ada.budget_usd) == (CUSTOM, 1, (), None)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (("tokens_per_day = 1000", ""), "ada: tokens_per_day is missing"),
        (("tokens_per_day = 1000", "tokens_per_day = 0"), "tokens_per_day must be 1 or more"),
        (("tokens_per_day = 1000", "tokens_per_day = true"), "tokens_per_day has the wrong type"),
        (("= 1000", "= 1000\ntoken_per_day = 1"), "ada: unknown setting token_per_day"),
        (("= 1000", "= 1000\nworkers = 0"), "workers must be 1 or more"),
        (("= 1000", "= 1000\nenvironment = ['NOT_SET_HERE']"), "NOT_SET_HERE is not set"),
        (("'repository'", "'missing'"), "not a Git repository"),
        (("'repository'", "'.'"), "not a Git repository"),
        (("['python']", "[]"), "skills must be a list"),
        (("['python']", "'python'"), "skills has the wrong type"),
        (("'-V']", "'-V']\ncheck = ['no-such-program']"), "cannot find the program"),
        (("command", "agent = 'other'\ncommand"), "agent must be claude, codex, opencode or local"),
        (("command", "agent = 'local'\ncommand"), "ada: url is missing"),
        (("[agents.ada]", "[agents.'a b']"), "not a valid agent name"),
        (("[agents.ada]", "[agents.ada"), "cannot read"),
    ],
)
def test_mistakes_are_explained(load, change, message):
    assert change[0] in AGENT
    with pytest.raises(ConfigError, match=message):
        load(AGENT.replace(*change))


def test_there_must_be_an_agent(load):
    with pytest.raises(ConfigError, match="agents"):
        load("max_attempts = 1")


def test_known_agents_only_need_their_name(load, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda program: f"/bin/{program}")
    settings = "\n".join(
        f"[agents.{name}]\nagent = '{name}'\narguments = ['--model', 'x']\n"
        "repository = 'repository'\nskills = ['code']\ntokens_per_day = 1"
        for name in ADAPTERS
    )
    for agent in load(settings).agents:
        assert agent.adapter is ADAPTERS[agent.name]
        assert agent.command[0] == f"/bin/{agent.name}"
        assert agent.command[-2:] == ("--model", "x")


def test_local_model(load):
    text = AGENT.replace(f"command = [{PYTHON}, '-V']", "agent = 'local'\nurl = 'u'\nmodel = 'm'")
    [agent] = load(text).agents
    assert agent.command[1:] == ("-P", "-m", "agent_dispatcher.local", "--url", "u", "--model", "m")
    # A small model copies its discarded change. The other agents do see it.
    assert not agent.show_discarded
    assert load(AGENT).agents[0].show_discarded
    assert load(text + "show_discarded = true\n").agents[0].show_discarded


def test_folder_of_the_file_can_be_used_in_the_commands(load, tmp_path):
    [agent] = load(AGENT + f"check = [{PYTHON}, '{{folder}}/check.py', '{{task}}']").agents
    assert agent.check[1:] == (f"{tmp_path.resolve()}/check.py", "{task}")


def test_agents_only_get_the_variables_they_need(load, monkeypatch):
    monkeypatch.setenv("SECRET_OF_THE_BANK", "1")
    monkeypatch.setenv("KEY_OF_THE_AGENT", "2")
    [agent] = load(AGENT + "environment = ['KEY_OF_THE_AGENT']").agents
    assert agent.secrets == {"KEY_OF_THE_AGENT": "2"}
    assert "KEY_OF_THE_AGENT" not in agent.environment
    assert agent.environment["PATH"] == os.environ["PATH"]
    assert "SECRET_OF_THE_BANK" not in agent.environment


@pytest.mark.parametrize("name", ["agent.cmd", "AGENT.BAT"])
def test_windows_scripts_cannot_get_the_prompt_as_an_argument(load, monkeypatch, name):
    monkeypatch.setattr("shutil.which", lambda program: f"C:\\npm\\{name}")
    with pytest.raises(ConfigError, match="must read the prompt from its input"):
        load(AGENT.replace("'-V'", "'run', '{prompt}'"))
    assert load(AGENT).agents[0].command[0].endswith(name)


def test_a_folder_inside_a_repository_is_not_enough(load, repository):
    (repository / "part").mkdir()
    commit(repository, a__txt="")
    assert git(repository, "status", "--short") == ""
    with pytest.raises(ConfigError, match="not a Git repository"):
        load(AGENT.replace("'repository'", "'repository/part'"))
