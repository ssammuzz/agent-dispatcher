"""Knows how to start each agent and how to read what it used.

The output formats were recorded from the real programs. See docs/adapters.md.
"""

import json
import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Usage:
    """Tokens of one attempt. ``input`` includes the ``cached`` ones."""

    input: int = 0
    cached: int = 0
    output: int = 0
    cost: float | None = None

    @property
    def tokens(self) -> int:
        return self.input + self.output


@dataclass(frozen=True, slots=True)
class Adapter:
    command: tuple[str, ...]
    read_usage: Callable[[str], Usage | None]


def _events(output: str) -> Iterator[dict]:
    """The JSON objects of the output, one per line. Anything else is skipped."""
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            yield event


def _claude(output: str) -> Usage | None:
    for event in _events(output):
        if event.get("type") == "result" and (usage := event.get("usage")):
            cached = usage.get("cache_read_input_tokens", 0)
            written = usage.get("cache_creation_input_tokens", 0)
            return Usage(
                input=usage["input_tokens"] + cached + written,
                cached=cached,
                output=usage["output_tokens"],
                cost=event.get("total_cost_usd"),
            )
    return None


def _codex(output: str) -> Usage | None:
    turns = [event["usage"] for event in _events(output) if event.get("type") == "turn.completed"]
    if not turns:
        return None
    # Codex does not report a price.
    return Usage(
        input=sum(usage["input_tokens"] for usage in turns),
        cached=sum(usage["cached_input_tokens"] for usage in turns),
        output=sum(usage["output_tokens"] for usage in turns),
    )


def _opencode(output: str) -> Usage | None:
    steps = [event["part"] for event in _events(output) if event.get("type") == "step_finish"]
    if not steps:
        return None
    tokens = [step["tokens"] for step in steps]
    cached = sum(step["cache"]["read"] for step in tokens)
    return Usage(
        input=sum(step["input"] + step["cache"]["write"] for step in tokens) + cached,
        cached=cached,
        output=sum(step["output"] + step["reasoning"] for step in tokens),
        cost=sum(step["cost"] for step in steps),
    )


def _last_line(output: str) -> Usage | None:
    """For any other program: a last line such as {"usage": {"input": 10, "output": 5}}."""
    for event in reversed(list(_events(output))):
        if isinstance(usage := event.get("usage"), dict):
            return Usage(**usage)
    return None


CUSTOM = Adapter((), _last_line)

ADAPTERS = {
    "claude": Adapter(
        ("claude", "-p", "--output-format", "json", "--permission-mode", "acceptEdits"), _claude
    ),
    "codex": Adapter(("codex", "exec", "--json", "--sandbox", "workspace-write"), _codex),
    "opencode": Adapter(("opencode", "run", "--format", "json"), _opencode),
}


def read_usage(adapter: Adapter, output: str) -> Usage | None:
    """What the attempt used, or None if the agent did not say it in a known way."""
    try:
        usage = adapter.read_usage(output)
    except (AttributeError, KeyError, TypeError):
        return None
    return usage if usage and _is_possible(usage) else None


def _is_possible(usage: Usage) -> bool:
    """A negative number would give the agent more budget."""
    numbers = (usage.input, usage.cached, usage.output)
    return all(type(number) is int and number >= 0 for number in numbers) and (
        usage.cost is None or (type(usage.cost) in (int, float) and 0 <= usage.cost < math.inf)
    )
