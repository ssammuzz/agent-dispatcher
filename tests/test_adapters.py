"""The fixtures are what the real programs printed. See docs/adapters.md."""

from pathlib import Path

import pytest

from agent_dispatcher.adapters import ADAPTERS, CUSTOM, Usage, read_usage

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    ("agent", "file", "usage"),
    [
        # 200 new tokens, 40 written to the cache and 60 read from it.
        ("claude", "claude.json", Usage(input=300, cached=60, output=45, cost=0.001912)),
        ("codex", "codex.jsonl", Usage(input=200, cached=60, output=80)),
        ("opencode", "opencode.jsonl", Usage(input=200, cached=60, output=80, cost=0.000306)),
    ],
)
def test_reads_what_each_program_used(agent, file, usage):
    output = (FIXTURES / file).read_text("utf-8")
    result = read_usage(ADAPTERS[agent], output)
    assert result.cost == pytest.approx(usage.cost)
    assert (result.input, result.cached, result.output) == (usage.input, usage.cached, usage.output)
    assert result.tokens == usage.input + usage.output


@pytest.mark.parametrize(
    ("agent", "file"), [("codex", "codex-fail.jsonl"), ("opencode", "opencode-fail.jsonl")]
)
def test_an_attempt_that_did_not_reach_the_model_used_nothing(agent, file):
    assert read_usage(ADAPTERS[agent], (FIXTURES / file).read_text("utf-8")) is None


@pytest.mark.parametrize("agent", ADAPTERS)
@pytest.mark.parametrize(
    "output",
    [
        "",
        "not json",
        "[1, 2]",
        "null",
        '{"type": "result", "usage": {}}',
        '{"type": "result", "usage": {"input_tokens": 1}}',
        '{"type": "turn.completed", "usage": null}',
        '{"type": "step_finish", "part": {"tokens": 5}}',
    ],
)
def test_an_unknown_format_is_not_an_error(agent, output):
    assert read_usage(ADAPTERS[agent], output) is None


def test_other_programs_can_say_it_in_their_last_line():
    output = 'Hello\n{"usage": {"input": 1, "output": 1}}\n{"usage": {"input": 10, "output": 5}}\n'
    assert read_usage(CUSTOM, output) == Usage(input=10, output=5)
    assert read_usage(CUSTOM, "Hello") is None


@pytest.mark.parametrize(
    "usage",
    ['"other": 1', '"input": -5', '"output": "5"', '"cost": NaN', '"cost": -1', '"input": true'],
)
def test_impossible_numbers_are_not_used(usage):
    assert read_usage(CUSTOM, f'{{"usage": {{{usage}}}}}') is None
