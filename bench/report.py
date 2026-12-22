"""Turns one or more files of results into tables.

python bench/report.py bench-results/results.jsonl
"""

import json
import random
import statistics
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path

WAYS = ("one agent", "clean retries", "self-review", "plan first", "team")


@dataclass(frozen=True, slots=True)
class Result:
    way: str
    repeat: int
    task: str
    # Passed the examples that the agent could see.
    passed: bool
    # Passed also the hidden cases, which is what counts.
    solved: bool
    attempts: int
    # Attempts that did not say what they used, such as the ones that took too long.
    unmeasured: int
    input: int
    output: int
    # Questions to the model, and how long it took to answer all of them.
    calls: int
    model_seconds: float
    seconds: float

    @property
    def tokens(self) -> int:
        return self.input + self.output


Runs = dict[tuple[str, str], list[Result]]


def load(files: Iterable[Path]) -> tuple[list[dict], Runs]:
    """The settings of each file, and the results of each model and way of working."""
    settings, runs = [], defaultdict(list)
    for file in files:
        first, *lines = file.read_text("utf-8").splitlines()
        settings.append(json.loads(first))
        for line in lines:
            result = Result(**json.loads(line))
            runs[settings[-1]["model"], result.way].append(result)
    # The models in the order of the files, and the ways always in the same order.
    models = list(dict.fromkeys(setting["model"] for setting in settings))
    order = sorted(runs, key=lambda key: (models.index(key[0]), WAYS.index(key[1])))
    return settings, {key: runs[key] for key in order}


def tokens_for_each_solved(results: list[Result]) -> float | None:
    """All the tokens, also those of the runs that failed, for each run that was solved."""
    solved = sum(result.solved for result in results)
    return sum(result.tokens for result in results) / solved if solved else None


def summary(runs: Runs) -> str:
    lines = [
        "| Model | Way | Solved | At the first try | Only the examples | Attempts"
        " | Tokens in / out | Tokens for each solved task | Median time of the model |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for (model, way), results in runs.items():
        solved = sum(result.solved for result in results)
        first = sum(result.solved and result.attempts == 1 for result in results)
        partly = sum(result.passed and not result.solved for result in results)
        attempts = sum(result.attempts for result in results)
        tokens_in = sum(result.input for result in results)
        tokens_out = sum(result.output for result in results)
        price = tokens_for_each_solved(results)
        seconds = statistics.median(result.model_seconds for result in results)
        lines.append(
            f"| {model} | {way} | {solved} of {len(results)} ({solved / len(results):.0%})"
            f" | {first} | {partly} | {attempts} | {tokens_in:,} / {tokens_out:,}"
            f" | {f'{price:,.0f}' if price else '-'}"
            f" | {seconds:.0f} s |"
        )
    return "\n".join(lines)


def by_task(runs: Runs) -> str:
    names = dict.fromkeys(result.task for results in runs.values() for result in results)
    lines = [
        f"| Task | {' | '.join(f'{model}, {way}' for model, way in runs)} |",
        f"| --- |{' --- |' * len(runs)}",
    ]
    for name in names:
        cells = []
        for results in runs.values():
            mine = [result.solved for result in results if result.task == name]
            cells.append(f"{sum(mine)} of {len(mine)}" if mine else "-")
        lines.append(f"| {name} | {' | '.join(cells)} |")
    return "\n".join(lines)


def mean_by_task(results: list[Result], value: Callable[[Result], float]) -> dict[str, float]:
    tasks = defaultdict(list)
    for result in results:
        tasks[result.task].append(value(result))
    return {task: statistics.fmean(values) for task, values in tasks.items()}


def interval(values: list[float], samples: int = 10_000) -> tuple[float, float, float]:
    """The average of one value for each task, and a 95 % interval.

    Repeats of one task look like each other, so the interval comes from choosing whole tasks
    at random again and again.
    """
    generator = random.Random(0)
    averages = sorted(
        statistics.fmean(generator.choices(values, k=len(values))) for _ in range(samples)
    )
    return (
        statistics.fmean(values),
        averages[int(samples * 0.025)],
        averages[int(samples * 0.975)],
    )


def solved_share(results: list[Result]) -> tuple[float, float, float]:
    return interval(list(mean_by_task(results, lambda result: result.solved).values()))


def difference(
    first: list[Result],
    second: list[Result],
    value: Callable[[Result], float] = lambda result: result.solved,
) -> tuple[float, float, float]:
    """How much more the second one gets, counting only the tasks that both have."""
    before, after = mean_by_task(first, value), mean_by_task(second, value)
    return interval([after[task] - before[task] for task in before if task in after])


def differences(runs: Runs) -> str:
    """Every pair of ways for each model, and then each way against one agent of a later model."""
    models = list(dict.fromkeys(model for model, _ in runs))
    pairs = [
        ((model, first), (model, second))
        for model in models
        for first, second in combinations(WAYS, 2)
    ] + [
        ((larger, "one agent"), (smaller, way))
        for smaller, larger in combinations(models, 2)
        for way in WAYS
    ]
    lines = []
    for first, second in pairs:
        if first in runs and second in runs:
            change, low, high = difference(runs[first], runs[second])
            against = first[1] if first[0] == second[0] else ", ".join(first)
            lines.append(
                f"- {', '.join(second)} against {against}: {change * 100:+.0f} points"
                f" (95 % interval: {low * 100:+.0f} to {high * 100:+.0f})"
            )
    return "\n".join(lines)


def print_tables(files: Iterable[Path]) -> None:
    settings, runs = load(files)
    if any(setting["answers"] == "simulated" for setting in settings):
        print("\nSIMULATED: there is no model, so these numbers say nothing about AI.")
    print(f"\n{summary(runs)}\n\n{by_task(runs)}\n\n{differences(runs)}")


if __name__ == "__main__":
    print_tables(map(Path, sys.argv[1:]))
