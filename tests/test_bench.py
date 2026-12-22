"""The tasks are possible, their hidden cases find mistakes, and the comparison works."""

import json
import shutil
import subprocess
import sys
from xml.etree import ElementTree

import pytest
from cases import failures
from chart import solved_chart, tokens_chart
from chat_server import ChatServer
from compare import TASKS, Settings, fixed_answer, run_task
from judge import HERE, cases, judge
from report import WAYS, Result, difference, differences, load, summary
from reviews import reviews
from solutions import SOLUTIONS

needs_sandbox = pytest.mark.skipif(not shutil.which("bwrap"), reason="needs bubblewrap")


def names_of(code):
    names = {}
    exec(code, names)
    return names


@pytest.mark.parametrize("task", TASKS)
def test_there_is_a_right_answer(task):
    names = names_of(SOLUTIONS[task])
    assert failures(cases(task, "visible"), names) == []
    assert failures(cases(task, "hidden"), names) == []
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
    "order": ("waiting.setdefault(name, set())", "pass"),
    "template": ("has_default and value is None", "has_default and name not in values"),
    "totals": ("if not number.is_finite():", "if False:"),
    # The rejected requests would count too.
    "limit": (
        "if len(recent) < limit:\n            recent.append(time)",
        "recent.append(time)\n        if len(recent) <= limit:",
    ),
}


@pytest.mark.parametrize("task", TASKS)
def test_hidden_cases_find_a_common_mistake(task):
    right, wrong = MISTAKES[task]
    assert right in SOLUTIONS[task]
    names = names_of(SOLUTIONS[task].replace(right, wrong))
    assert failures(cases(task, "visible"), names) == []
    assert failures(cases(task, "hidden"), names)


class TestJudge:
    @pytest.fixture
    def run(self, tmp_path):
        """Judge a program that also does something else when it starts."""

        def run(extra="", trusted=False):
            file = tmp_path / "split.py"
            file.write_text(f"{extra}\n{SOLUTIONS['split']}", "utf-8")
            return judge(file, "hidden", trusted)

        return run

    @pytest.mark.parametrize("trusted", [True, pytest.param(False, marks=needs_sandbox)])
    def test_right_and_wrong_programs(self, run, trusted):
        assert run(trusted=trusted) == (True, "")
        right, text = run("raise ValueError('bad')", trusted)
        assert not right
        assert text.endswith("ValueError: bad")

    def test_a_program_that_stops_by_itself_is_not_right(self, run):
        assert run("raise SystemExit(0)", trusted=True) == (False, "split.py ended the program")

    def test_a_missing_file_is_explained(self, tmp_path):
        assert judge(tmp_path / "split.py", "visible") == (False, "split.py does not exist")

    @needs_sandbox
    def test_the_program_cannot_see_files_or_variables(self, run, tmp_path, monkeypatch):
        secret = tmp_path / "secret.txt"
        secret.write_text("hello")
        monkeypatch.setenv("SECRET", "hello")
        text = run(
            f"import os; from pathlib import Path\n"
            f"print(Path({str(secret)!r}).exists(), 'SECRET' in os.environ)\n"
            f"print(sorted(os.listdir('.')))\n"
            f"print(Path({str(HERE)!r}).exists())"
        )[1]
        assert text.splitlines() == ["False False", "['cases.py', 'split.py']", "False"]

    @needs_sandbox
    def test_the_program_cannot_change_its_folder(self, run):
        assert "Read-only file system" in run("open('new.txt', 'w')")[1]

    @needs_sandbox
    def test_the_program_has_no_network(self, run):
        with subprocess.Popen(
            [sys.executable, "-m", "http.server", "0", "--bind", "127.0.0.1"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={"PYTHONUNBUFFERED": "1"},
            text=True,
        ) as server:
            port = server.stdout.readline().split("port ")[1].split()[0]
            code = f"import socket; socket.create_connection(('127.0.0.1', {port}), 3)"
            subprocess.run([sys.executable, "-c", code], check=True)
            assert "Connection refused" in run(code)[1]
            server.terminate()

    @needs_sandbox
    def test_the_program_has_limits(self, run, monkeypatch):
        assert "MemoryError" in run("bytearray(2_000_000_000)")[1]
        right, text = run("print('x' * 5_000_000)")
        assert not right
        assert len(text) <= 1_000_000
        monkeypatch.setattr("judge.LIMITS", ("--cpu=1",))
        assert run("while True: pass") == (False, "it went over a limit of time or memory")
        monkeypatch.setattr("judge.LIMITS", ())
        monkeypatch.setattr("judge.SECONDS", 1)
        assert run("while True: pass") == (False, "it took too long")


def compare(folder, *arguments):
    command = [sys.executable, str(HERE / "compare.py"), *arguments]
    return subprocess.run(command, cwd=folder, capture_output=True, text=True)


def test_comparison_without_a_model(tmp_path):
    arguments = ("--simulated", "--repeats", "1", "--tasks", "split", "order")
    result = compare(tmp_path, *arguments)
    assert result.returncode == 0, result.stderr
    assert "SIMULATED" in result.stdout
    assert "| none | one agent | 2 of 2 (100.0%) | 0 | 0 | 4 |" in result.stdout
    assert "| none | self-review | 2 of 2 (100.0%) | 2 | 0 | 2 |" in result.stdout
    assert "| none | plan first | 2 of 2 (100.0%) | 0 | 0 | 4 |" in result.stdout
    assert "| none | team | 2 of 2 (100.0%) | 2 | 0 | 2 |" in result.stdout

    file = tmp_path / "bench-results/results.jsonl"
    [settings], runs = load([file])
    assert settings["answers"] == "simulated"
    # The first answer is always wrong. One agent needs another attempt, and the others a review.
    expected = [
        ("one agent", 2, 2),
        ("clean retries", 2, 2),
        ("self-review", 1, 3),
        ("plan first", 2, 4),
        ("team", 1, 4),
    ]
    for way, attempts, calls in expected:
        assert [(run.attempts, run.calls) for run in runs["none", way]] == [(attempts, calls)] * 2

    # A run that was left halfway is done again, and nothing else.
    lines = file.read_text("utf-8").splitlines(keepends=True)
    file.write_text("".join(lines[:-1]), "utf-8")
    again = compare(tmp_path, *arguments)
    assert again.stdout.startswith("1 order, team: solved")
    assert "other settings" in compare(tmp_path, *arguments, "--tokens", "5").stderr


def test_each_attempt_has_its_own_seed(tmp_path):
    """With the same seed, a model repeats the same mistake until the tokens end."""

    with ChatServer(fixed_answer) as server:
        settings = Settings(server.url, "none", {"top_k": 20}, 40_000, 1, simulated=True)
        for repeat in (1, 2):
            run_task(tmp_path / str(repeat), settings, "one agent", repeat, "split")
        seeds = [(request["seed"], request["top_k"]) for request in server.requests]
    assert seeds == [(101, 20), (102, 20), (201, 20), (202, 20)]


def test_repeats_can_be_divided_between_computers(tmp_path):
    arguments = ("--tasks", "split", "--ways", "team", "--first", "2", "--repeats", "3")
    result = compare(tmp_path, "--simulated", *arguments)
    assert [line[:7] for line in result.stdout.splitlines()[:2]] == ["2 split", "3 split"]


def test_tokens_are_the_limit(tmp_path):
    result = compare(
        tmp_path, "--simulated", "--repeats", "1", "--tasks", "split", "--tokens", "1000"
    )
    assert "| none | one agent | 0 of 1 (0.0%) | 0 | 0 | 1 |" in result.stdout


@needs_sandbox
def test_a_server_that_does_not_answer_is_not_a_bad_result(tmp_path):
    arguments = ("--url", "http://127.0.0.1:9/v1", "--model", "none", "--tasks", "split")
    result = compare(tmp_path, *arguments)
    assert result.returncode == 1
    assert "refused" in result.stderr
    assert len((tmp_path / "bench-results/results.jsonl").read_text().splitlines()) == 1


def test_without_a_sandbox_nothing_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    result = compare(tmp_path, "--url", "http://127.0.0.1:9/v1", "--model", "none")
    assert result.returncode == 1
    assert "is not installed" in result.stderr


def result_of(task, solved, way="team", **values):
    zeros = dict.fromkeys(("unmeasured", "input", "output", "calls"), 0)
    values = zeros | {"attempts": 1, "model_seconds": 1.0, "seconds": 1.0} | values
    return Result(way=way, repeat=1, task=task, passed=True, solved=solved, **values)


def test_difference_counts_tasks_and_not_repeats():
    """Ten repeats of one task are one piece of evidence, not ten."""
    first = [result_of("a", False)] * 10 + [result_of("b", True)]
    second = [result_of("a", True)] * 10 + [result_of("b", True)]
    change, low, high = difference(first, second)
    assert (change, low, high) == (0.5, 0.0, 1.0)


def test_every_pair_of_ways_is_compared():
    runs = {("m", way): [result_of("a", way == "team", way)] for way in WAYS}
    lines = differences(runs).splitlines()
    assert len(lines) == 10
    assert (
        lines[3] == "- m, team against one agent: +100.0 points (95 % interval: +100.0 to +100.0)"
    )


def test_a_small_team_is_compared_with_one_large_agent():
    runs = {
        ("small", "team"): [result_of("a", False)],
        ("large", "one agent"): [result_of("a", True)],
        ("large", "team"): [result_of("a", True)],
    }
    assert differences(runs).splitlines() == [
        "- large, team against one agent: +0.0 points (95 % interval: +0.0 to +0.0)",
        "- small, team against large, one agent: -100.0 points (95 % interval: -100.0 to -100.0)",
    ]


def test_reviews_are_judged():
    """The reviewer approved a wrong program, and somebody broke a right one."""
    wrong = "def split(cents, weights):\n    return []\n"
    program = "FILE: split.py\n```python\n{}```\n"
    attempt = {"way": "team", "task": "split"}
    counts = reviews(
        [
            attempt | {"output": f"{program.format(wrong)}\nREVIEW\nAPPROVED"},
            attempt
            | {
                "output": program.format(SOLUTIONS["split"])
                + "\nREVIEW\nIt is wrong\n"
                + program.format(wrong)
            },
            attempt | {"output": "No program and no\nREVIEW\n"},
        ],
        trusted=True,
    )
    assert counts["team"] == {
        "It was wrong, and it stayed wrong": 1,
        "Approved, but wrong": 1,
        "It was right, and the review broke it": 1,
    }


def test_summary_divides_all_the_tokens_between_the_solved_tasks():
    results = [
        result_of("a", True, input=100, output=20),
        result_of("b", False, input=300, output=80, attempts=3),
    ]
    row = summary({("m", "team"): results}).splitlines()[-1]
    assert row == "| m | team | 1 of 2 (50.0%) | 1 | 1 | 4 | 400 / 100 | 500 | 1 s |"


def test_results_are_json(tmp_path):
    compare(tmp_path, "--simulated", "--repeats", "1", "--tasks", "split")
    lines = (tmp_path / "bench-results/results.jsonl").read_text("utf-8").splitlines()
    assert {"model", "options", "tokens", "computer", "version", "date"} <= json.loads(
        lines[0]
    ).keys()


def test_charts_have_one_mark_for_each_way():
    runs = {
        ("a <model>", "one agent"): [result_of("a", False, input=90), result_of("b", False)],
        ("a <model>", "team"): [result_of("a", True, input=1500), result_of("b", False)],
    }
    solved, tokens = solved_chart(runs), tokens_chart(runs)
    for chart in (solved, tokens):
        ElementTree.fromstring(chart)  # It is valid, even with symbols in the names.
    assert solved.count("<circle") == 2
    assert ">0.0%<" in solved
    assert ">50.0%<" in solved
    assert ">1,500<" in tokens
    assert "None was solved" in tokens


def test_the_published_results_are_complete():
    settings, runs = load(sorted((HERE / "results").glob("*/results.jsonl")))
    assert [setting["answers"] for setting in settings] == ["real", "real"]
    assert len(runs) == 2 * len(WAYS)
    everything = {(task, repeat) for task in TASKS for repeat in range(1, 11)}
    for results in runs.values():
        assert len(results) == len(everything)
        assert {(result.task, result.repeat) for result in results} == everything
