"""Reads the TOML file that describes the agents."""

import os
import shutil
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from agent_dispatcher.adapters import ADAPTERS, CUSTOM, Adapter
from agent_dispatcher.notes import ID
from agent_dispatcher.workspace import is_repository

PROMPT = "{prompt}"
TASK = "{task}"
ATTEMPT = "{attempt}"
FOLDER = "{folder}"
# With -P, the files of the repository cannot replace the modules of Python.
LOCAL = (sys.executable, "-P", "-m", "agent_dispatcher.local")

# What programs need to start. Anything else, such as a password, is named by the person.
ENVIRONMENT = """
PATH PATHEXT HOME USER LOGNAME SHELL LANG LANGUAGE LC_ALL LC_CTYPE TERM TZ TMPDIR TEMP TMP
SYSTEMROOT SYSTEMDRIVE WINDIR COMSPEC USERNAME USERPROFILE HOMEDRIVE HOMEPATH APPDATA LOCALAPPDATA
PROGRAMDATA PROGRAMFILES PROGRAMFILES(X86) COMMONPROGRAMFILES NUMBER_OF_PROCESSORS
PROCESSOR_ARCHITECTURE VIRTUAL_ENV XDG_CONFIG_HOME XDG_DATA_HOME XDG_CACHE_HOME XDG_RUNTIME_DIR
HTTP_PROXY HTTPS_PROXY NO_PROXY http_proxy https_proxy no_proxy SSL_CERT_FILE SSL_CERT_DIR
NODE_EXTRA_CA_CERTS
""".split()


class ConfigError(Exception):
    """The configuration has a mistake that only a person can fix."""


@dataclass(frozen=True, slots=True)
class AgentConfig:
    name: str
    adapter: Adapter
    command: tuple[str, ...]
    repository: Path
    skills: frozenset[str]
    budget: int
    budget_usd: float | None
    workers: int
    environment: Mapping[str, str]
    setup: tuple[str, ...] = ()
    check: tuple[str, ...] = ()
    protected: tuple[str, ...] = ()
    # Only for the agent. The setup and the check run code that an agent could have written.
    secrets: Mapping[str, str] = field(default_factory=dict)
    # After a failure, the next attempt sees the change that was discarded.
    show_discarded: bool = True


@dataclass(frozen=True, slots=True)
class Config:
    agents: tuple[AgentConfig, ...]
    timeout: float
    max_attempts: int
    branch: str
    state: Path


def load_config(path: Path) -> Config:
    """Relative paths start at the folder of the file."""
    try:
        data = tomllib.loads(path.read_text("utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"cannot read {path}: {error}") from None

    base = path.resolve().parent
    reader = _Reader("the file", data)
    agents = reader.take("agents", dict)
    config = Config(
        agents=tuple(_agent(name, values, base) for name, values in agents.items()),
        timeout=reader.positive("timeout_minutes", 30) * 60,
        max_attempts=reader.positive("max_attempts", 3),
        branch=reader.take("branch", str, "agents"),
        state=base / ".agent-dispatcher",
    )
    reader.finish()
    if not config.agents:
        raise ConfigError("there are no agents")
    return config


def _agent(name: str, values: object, base: Path) -> AgentConfig:
    if not ID.fullmatch(name):
        raise ConfigError(f"{name!r} is not a valid agent name")
    if not isinstance(values, dict):
        raise ConfigError(f"{name}: expected a table [agents.{name}]")
    reader = _Reader(name, values)
    # So a check can live where the agent cannot change it.
    reader.replace(FOLDER, str(base))
    is_local = reader.values.get("agent") == "local"
    adapter, command = _command(reader)
    repository = (base / reader.take("repository", str)).resolve()
    if not repository.is_dir() or not is_repository(repository):
        raise ConfigError(f"{name}: {repository} is not a Git repository with at least one commit")
    agent = AgentConfig(
        name=name,
        adapter=adapter,
        command=command,
        repository=repository,
        skills=frozenset(reader.words("skills")),
        budget=reader.positive("tokens_per_day"),
        budget_usd=reader.positive("usd_per_day", None),
        workers=reader.positive("workers", 1),
        environment={name: os.environ[name] for name in ENVIRONMENT if name in os.environ},
        secrets=_secrets(name, reader.words("environment", ())),
        setup=_program(name, reader.words("setup", ())),
        check=_program(name, reader.words("check", ())),
        protected=reader.words("protected", ()),
        # Small models copy the discarded change, with the same mistake. See docs/evaluation.md.
        show_discarded=reader.take("show_discarded", bool, not is_local),
    )
    reader.finish()
    return agent


def _command(reader: "_Reader") -> tuple[Adapter, tuple[str, ...]]:
    """The program of a known agent, a local model, or any command."""
    kind = reader.take("agent", str, None)
    if kind is None:
        return CUSTOM, _program(reader.name, reader.words("command"))
    arguments = reader.words("arguments", ())
    if kind == "local":
        url, model = reader.take("url", str), reader.take("model", str)
        return CUSTOM, (*LOCAL, "--url", url, "--model", model, *arguments)
    if kind not in ADAPTERS:
        raise ConfigError(f"{reader.name}: agent must be {', '.join(ADAPTERS)} or local")
    adapter = ADAPTERS[kind]
    return adapter, _program(reader.name, (*adapter.command, *arguments))


def _secrets(name: str, variables: tuple[str, ...]) -> dict[str, str]:
    if missing := [variable for variable in variables if variable not in os.environ]:
        raise ConfigError(f"{name}: the variable {missing[0]} is not set")
    return {variable: os.environ[variable] for variable in variables}


def _program(name: str, words: tuple[str, ...]) -> tuple[str, ...]:
    """Find the program now, so a typo is not discovered in the middle of the work."""
    if not words:
        return ()
    program = shutil.which(words[0])
    if not program:
        raise ConfigError(f"{name}: cannot find the program {words[0]!r}")
    if program.lower().endswith((".bat", ".cmd")) and any(PROMPT in word for word in words):
        # Windows runs these files with cmd.exe, which could execute part of the note.
        raise ConfigError(f"{name}: {words[0]} must read the prompt from its input, not {PROMPT}")
    return (program, *words[1:])


class _Reader:
    """Takes values out of a table and complains about wrong, missing or unknown ones."""

    _required = object()

    def __init__(self, name: str, values: dict) -> None:
        self.name = name
        self.values = dict(values)

    def take(self, key: str, kind: type, default: object = _required):
        value = self.values.pop(key, default)
        if value is self._required:
            raise ConfigError(f"{self.name}: {key} is missing")
        if value is not default and type(value) is not kind:
            raise ConfigError(f"{self.name}: {key} has the wrong type")
        return value

    def positive(self, key: str, default: object = _required):
        value = self.take(key, int, default)
        if value is not default and value < 1:
            raise ConfigError(f"{self.name}: {key} must be 1 or more")
        return value

    def words(self, key: str, default: object = _required) -> tuple[str, ...]:
        value = self.take(key, list, default)
        if value is not default and not (value and all(type(word) is str for word in value)):
            raise ConfigError(f"{self.name}: {key} must be a list of texts")
        return tuple(value)

    def replace(self, old: str, new: str) -> None:
        """Replace a text in every list."""
        for key, value in self.values.items():
            if isinstance(value, list):
                self.values[key] = [
                    word.replace(old, new) if type(word) is str else word for word in value
                ]

    def finish(self) -> None:
        if self.values:
            raise ConfigError(f"{self.name}: unknown setting {', '.join(self.values)}")
