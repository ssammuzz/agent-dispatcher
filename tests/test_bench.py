"""The tasks are possible, their hidden cases find mistakes, and the comparison works."""

import json
import subprocess
import sys
import tomllib

import pytest
from cases import HERE, failures
from solutions import SOLUTIONS

TASKS = tomllib.loads((HERE / "tasks.toml").read_text("utf-8"))


def names_of(code):
    names = {}
    exec(code, names)
    return names


@pytest.mark.parametrize("task", TASKS)
def test_there_is_a_right_answer(task):
    names = names_of(SOLUTIONS[task])
    assert failures(task, "visible", names) == []
    assert failures(task, "hidden", names) == []
    assert f"Write {task}.py" in TASKS[task]["text"]


# Mistakes that are easy to make, and that the visible examples do not find.
MISTAKES = {
    "duration": ("if not match or not any(match.groups()):", "if not match:"),
    "pages": ("if last < first:", "if False:"),
    "split": ("cents * weight // total", "int(cents * weight / total)"),
    "money": ("any(len(group) != 3 for group in groups)", "False"),
    "version": ("if rc is not None:", "if False:"),
    "repeats": ("line.rstrip() for line in lines if line.strip()", "line for line in lines"),
    "words": (r"[^\W\d_]", r"[a-z]"),
    "latest": (">= best", "> best"),
    "order": ("min(free)", "free[0]"),
    "template": ("has_default and value is None", "has_default and name not in values"),
    "totals": ("if not number.is_finite():", "if False:"),
    "limit": (">= window", "> window"),
}


@pytest.mark.parametrize("task", TASKS)
def test_hidden_cases_find_a_common_mistake(task):
    right, wrong = MISTAKES[task]
    assert right in SOLUTIONS[task]
    names = names_of(SOLUTIONS[task].replace(right, wrong))
    assert failures(task, "hidden", names)


def compare(folder, *arguments):
    command = [sys.executable, str(HERE / "compare.py"), "--simulated", *arguments]
    return subprocess.run(command, cwd=folder, capture_output=True, text=True)


def test_comparison_without_a_model(tmp_path):
    arguments = ("--repeats", "1", "--tasks", "split", "order")
    result = compare(tmp_path, *arguments)
    assert result.returncode == 0, result.stderr
    assert "SIMULATED" in result.stdout
    assert "| one agent | 2 of 2 (100%) | 0 |" in result.stdout
    assert "| team | 2 of 2 (100%) | 0 |" in result.stdout

    first, *lines = (tmp_path / "bench-results/results.jsonl").read_text().splitlines()
    assert json.loads(first)["answers"] == "simulated"
    results = [json.loads(line) for line in lines]
    # The first answer is always wrong. One agent needs another attempt, and the team a review.
    assert [(result["way"], result["attempts"]) for result in results] == [
        ("one agent", 2),
        ("team", 1),
    ] * 2

    again = compare(tmp_path, *arguments)
    assert again.stdout.splitlines()[0] == ""  # Nothing is repeated.
    assert "other settings" in compare(tmp_path, *arguments, "--tokens", "5").stderr


def test_tokens_are_the_limit(tmp_path):
    result = compare(tmp_path, "--repeats", "1", "--tasks", "split", "--tokens", "1000")
    assert "| one agent | 0 of 1 (0%) | 0 | - |" in result.stdout


def test_a_server_that_does_not_answer_is_not_a_bad_result(tmp_path):
    command = [sys.executable, str(HERE / "compare.py"), "--url", "http://127.0.0.1:9/v1"]
    command += ["--model", "none", "--tasks", "split"]
    result = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 1
    assert "refused" in result.stderr
    assert len((tmp_path / "bench-results/results.jsonl").read_text().splitlines()) == 1
