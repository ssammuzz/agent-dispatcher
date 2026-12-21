import sys

import pytest

from agent_dispatcher.config import ConfigError, load_config

AGENT = f"""
[agents.ada]
command = ['{sys.executable}', '-V']
folder = 'work'
skills = ['python']
budget = 1000
"""


@pytest.fixture
def load(tmp_path):
    (tmp_path / "work").mkdir()

    def load(text):
        path = tmp_path / "agents.toml"
        path.write_text(text, "utf-8")
        return load_config(path)

    return load


def test_folders_start_at_the_file_and_the_rest_has_defaults(load, tmp_path):
    config = load(AGENT)
    [ada] = config.agents
    assert ada.folder == (tmp_path / "work").resolve()
    assert config.logs == tmp_path.resolve() / "logs"
    assert (config.timeout, config.max_attempts, ada.check) == (1800, 3, ())


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (("budget = 1000", ""), "ada: budget is missing"),
        (("budget = 1000", "budget = 0"), "ada: budget must be 1 or more"),
        (("budget = 1000", "budget = true"), "ada: budget has the wrong type"),
        (("budget = 1000", "budget = 1000\nbuget = 1"), "ada: unknown setting buget"),
        (("'work'", "'missing'"), "does not exist"),
        (("['python']", "[]"), "skills must be a list"),
        (("['python']", "'python'"), "skills has the wrong type"),
        (("'-V']", "'-V']\ncheck = ['no-such-program']"), "cannot find the program"),
        (("[agents.ada]", "[agents.'a b']"), "not a valid agent name"),
        (("[agents.ada]", "[agents.ada"), "cannot read"),
    ],
)
def test_mistakes_are_explained(load, change, message):
    assert change[0] in AGENT
    with pytest.raises(ConfigError, match=message):
        load(AGENT.replace(*change))


def test_two_agents_cannot_share_a_folder(load):
    with pytest.raises(ConfigError, match="ada and bob use the same folder"):
        load(AGENT + AGENT.replace("ada", "bob").replace("'work'", "'./work/../work'"))


def test_there_must_be_an_agent(load):
    with pytest.raises(ConfigError, match="agents"):
        load("max_attempts = 1")


@pytest.mark.parametrize("name", ["agent.cmd", "AGENT.BAT"])
def test_windows_scripts_cannot_get_the_prompt_as_an_argument(load, monkeypatch, name):
    monkeypatch.setattr("shutil.which", lambda program: f"C:\\npm\\{name}")
    with pytest.raises(ConfigError, match="must read the prompt from its input"):
        load(AGENT.replace("'-V'", "'run', '{prompt}'"))
    assert load(AGENT).agents[0].command[0].endswith(name)
