"""Reads the TOML file that describes the agents."""

import shutil
import tomllib
from dataclasses import dataclass
from pathlib import Path

from agent_dispatcher.notes import ID

PROMPT = "{prompt}"


class ConfigError(Exception):
    """The configuration has a mistake that only a person can fix."""


@dataclass(frozen=True, slots=True)
class AgentConfig:
    name: str
    command: tuple[str, ...]
    folder: Path
    skills: frozenset[str]
    budget: int
    check: tuple[str, ...] = ()
    cleanup: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Config:
    agents: tuple[AgentConfig, ...]
    timeout: float
    max_attempts: int
    logs: Path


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
        logs=base / reader.take("logs", str, "logs"),
    )
    reader.finish()
    if not config.agents:
        raise ConfigError("there are no agents")
    folders: dict[Path, str] = {}
    for agent in config.agents:
        other = folders.setdefault(agent.folder, agent.name)
        if other != agent.name:
            raise ConfigError(
                f"{other} and {agent.name} use the same folder, so their changes would mix"
            )
    return config


def _agent(name: str, values: object, base: Path) -> AgentConfig:
    if not ID.fullmatch(name):
        raise ConfigError(f"{name!r} is not a valid agent name")
    if not isinstance(values, dict):
        raise ConfigError(f"{name}: expected a table [agents.{name}]")
    reader = _Reader(name, values)
    folder = (base / reader.take("folder", str)).resolve()
    if not folder.is_dir():
        raise ConfigError(f"{name}: the folder {folder} does not exist")
    agent = AgentConfig(
        name=name,
        command=_program(name, reader.words("command")),
        folder=folder,
        skills=frozenset(reader.words("skills")),
        budget=reader.positive("budget"),
        check=_program(name, reader.words("check", ())),
        cleanup=_program(name, reader.words("cleanup", ())),
    )
    reader.finish()
    return agent


def _program(name: str, words: tuple[str, ...]) -> tuple[str, ...]:
    """Find the program now, so a typo does not cost three attempts per task."""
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

    def positive(self, key: str, default: object = _required) -> int:
        value = self.take(key, int, default)
        if value < 1:
            raise ConfigError(f"{self.name}: {key} must be 1 or more")
        return value

    def words(self, key: str, default: object = _required) -> tuple[str, ...]:
        value = self.take(key, list, default)
        if value is not default and not (value and all(type(word) is str for word in value)):
            raise ConfigError(f"{self.name}: {key} must be a list of texts")
        return tuple(value)

    def finish(self) -> None:
        if self.values:
            raise ConfigError(f"{self.name}: unknown setting {', '.join(self.values)}")
