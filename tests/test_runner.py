"""Runs real programs. The agents are short scripts, not AI models."""

import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from agent_dispatcher.config import AgentConfig, Config
from agent_dispatcher.notes import write_status
from agent_dispatcher.runner import Runner

SAVE_PROMPT = "import sys; open('prompt.txt', 'wb').write(sys.stdin.buffer.read())"
COUNT = "open('runs.txt', 'a').write('x')"
WAIT_FOR_GO = "import pathlib, time\nwhile not pathlib.Path('go.txt').exists(): time.sleep(0.02)"
SLEEP = "import time; open('started.txt', 'w').close(); time.sleep(60)"


@pytest.fixture
def setup(tmp_path):
    """Build a runner with one folder per agent. ``said`` collects its messages."""

    def setup(note, *scripts, check="", cleanup="", timeout=30.0, max_attempts=3, arguments=()):
        path = tmp_path / "tasks.md"
        path.write_text(note, "utf-8")
        agents = []
        for number, script in enumerate(scripts):
            folder = tmp_path / f"folder-{number}"
            folder.mkdir()
            agents.append(
                AgentConfig(
                    name=f"agent-{number}",
                    command=(sys.executable, "-c", script, *arguments),
                    folder=folder,
                    skills=frozenset({"python"}),
                    budget=1_000_000,
                    check=(sys.executable, "-c", check) if check else (),
                    cleanup=(sys.executable, "-c", cleanup) if cleanup else (),
                )
            )
        config = Config(tuple(agents), timeout, max_attempts, tmp_path / "logs")
        said = []
        return Runner(path, config, said.append), path, said

    return setup


def wait_for(condition):
    deadline = time.monotonic() + 20
    while not condition():
        assert time.monotonic() < deadline, "it took too long"
        time.sleep(0.02)


def test_agent_reads_the_task_and_the_note_is_ticked(setup, tmp_path):
    note = "- [ ] a | Añadir ñandú | python | p1 | 10\n    Two\n    lines.\n"
    runner, path, _ = setup(note, SAVE_PROMPT)
    runner.run()
    prompt = (tmp_path / "folder-0/prompt.txt").read_bytes().decode()
    assert prompt == "Añadir ñandú\n\nTwo\nlines.\n"
    assert path.read_text("utf-8") == note.replace("[ ]", "[x]")


def test_prompt_can_be_an_argument(setup, tmp_path):
    script = "import sys; open('prompt.txt', 'w').write(sys.argv[1])"
    runner, *_ = setup(
        '- [ ] a | Say "hi" & $HOME | python | p1 | 10', script, arguments=["{prompt}"]
    )
    runner.run()
    assert (tmp_path / "folder-0/prompt.txt").read_text() == 'Say "hi" & $HOME\n'


def test_check_decides_if_the_task_is_done(setup, tmp_path):
    """The agent always says that it finished, but the check needs two runs."""
    check = "import sys; sys.exit(len(open('runs.txt').read()) < 2)"
    runner, path, said = setup("- [ ] a | A | python | p1 | 10", COUNT, check=check)
    runner.run()
    assert said == [
        "a: agent-0 started attempt 1",
        "a: the check failed: exit code 1. It will be tried again",
        "a: agent-0 started attempt 2",
        "a: done",
    ]
    assert "[x]" in path.read_text("utf-8")


def test_task_is_blocked_and_the_next_one_waits(setup):
    note = "- [ ] a | A | python | p1 | 10\n- [ ] b | B | python | p1 | 10 | after: a\n"
    runner, path, said = setup(note, "raise SystemExit(3)", max_attempts=2)
    runner.run()
    assert said[-1] == "a: exit code 3. Blocked after 2 attempts"
    assert path.read_text("utf-8") == note.replace("[ ] a", "[!] a")


def test_cleanup_runs_only_after_a_failure(setup, tmp_path):
    note = "- [ ] a | A | python | p1 | 10"
    runner, *_ = setup(
        note,
        COUNT,
        check="import sys; sys.exit(len(open('runs.txt').read()) < 2)",
        cleanup="open('cleaned.txt', 'a').write('x')",
    )
    runner.run()
    assert (tmp_path / "folder-0/cleaned.txt").read_text() == "x"


def test_output_is_saved_for_each_attempt(setup, tmp_path):
    script = "import sys; print('to stdout', flush=True); sys.exit('to stderr')"
    runner, *_ = setup("- [ ] a | A | python | p1 | 10", script, max_attempts=2)
    runner.run()
    logs = sorted((tmp_path / "logs").iterdir())
    assert [log.name for log in logs] == ["a.1.log", "a.2.log"]
    assert logs[0].read_text().split("\n")[:2] == ["to stdout", "to stderr"]


def test_agents_work_at_the_same_time(setup):
    """Each agent waits for the other one, so in turns they would never finish."""
    script = (
        "import pathlib, time\n"
        "pathlib.Path('here.txt').touch()\n"
        "while len(list(pathlib.Path('..').glob('*/here.txt'))) < 2: time.sleep(0.02)"
    )
    note = "- [ ] a | A | python | p1 | 10\n- [ ] b | B | python | p1 | 10\n"
    runner, path, _ = setup(note, script, script, timeout=20, max_attempts=1)
    runner.run()
    assert path.read_text("utf-8").count("[x]") == 2


def test_slow_agent_is_stopped_with_its_children(setup, tmp_path):
    child = "import time; time.sleep(2); open('child.txt', 'w').close()"
    script = (
        "import subprocess, sys, time\n"
        f"subprocess.Popen([sys.executable, '-c', {child!r}])\n"
        "time.sleep(60)"
    )
    runner, _, said = setup("- [ ] a | A | python | p1 | 10", script, timeout=1, max_attempts=1)
    start = time.monotonic()
    runner.run()
    assert time.monotonic() - start < 10
    assert said[-1] == "a: took too long. Blocked after 1 attempts"
    time.sleep(2)
    assert not (tmp_path / "folder-0/child.txt").exists()


def test_new_tasks_are_taken_while_it_runs(setup, tmp_path):
    runner, path, _ = setup("- [ ] a | A | python | p1 | 10\n", WAIT_FOR_GO)
    worker = threading.Thread(target=runner.run)
    worker.start()
    wait_for(lambda: "[/] a" in path.read_text("utf-8"))
    with path.open("a", encoding="utf-8") as file:
        file.write("- [ ] b | B | python | p1 | 10\n")
    (tmp_path / "folder-0/go.txt").touch()
    worker.join(20)
    assert path.read_text("utf-8").count("[x]") == 2


def test_mistake_in_the_note_does_not_stop_the_work(setup, tmp_path):
    runner, path, said = setup("- [ ] a | A | python | p1 | 10\n", WAIT_FOR_GO)
    worker = threading.Thread(target=runner.run)
    worker.start()
    wait_for(lambda: "[/] a" in path.read_text("utf-8"))
    with path.open("a", encoding="utf-8") as file:
        file.write("- [ ] b | half written\n")
    wait_for(lambda: any("line 2" in message for message in said))
    (tmp_path / "folder-0/go.txt").touch()
    worker.join(20)
    assert "[x] a" in path.read_text("utf-8")
    assert sum("line 2" in message for message in said) == 1


def test_finished_task_is_not_repeated_if_the_note_was_missing(setup, tmp_path):
    runner, path, said = setup("- [ ] a | A | python | p1 | 10\n", f"{COUNT}\n{WAIT_FOR_GO}")
    worker = threading.Thread(target=runner.run, args=[True], daemon=True)
    worker.start()
    wait_for(lambda: "[/] a" in path.read_text("utf-8"))
    path.rename(tmp_path / "moved.md")
    (tmp_path / "folder-0/go.txt").touch()
    wait_for(lambda: "a: done" in said)
    time.sleep(1.5)
    (tmp_path / "moved.md").rename(path)
    wait_for(lambda: "[x] a" in path.read_text("utf-8"))
    time.sleep(1.5)
    assert (tmp_path / "folder-0/runs.txt").read_text() == "x"


def test_finished_task_is_not_repeated_if_its_status_cannot_be_saved(setup, tmp_path, monkeypatch):
    runner, path, said = setup("- [ ] a | A | python | p1 | 10\n", COUNT)
    failures = iter([False, True, True])  # Saving [/] works, and saving [x] fails twice.

    def sometimes(*arguments):
        if next(failures, False):
            raise PermissionError("the note is in use")
        return write_status(*arguments)

    monkeypatch.setattr("agent_dispatcher.runner.write_status", sometimes)
    worker = threading.Thread(target=runner.run, args=[True], daemon=True)
    worker.start()
    wait_for(lambda: "[x] a" in path.read_text("utf-8"))
    assert (tmp_path / "folder-0/runs.txt").read_text() == "x"
    assert sum("in use" in message for message in said) == 1


@pytest.mark.skipif(os.name == "nt", reason="Windows cannot send this signal to one program")
@pytest.mark.parametrize("name", ["SIGINT", "SIGTERM"])
def test_stopping_it_frees_the_task(tmp_path, name):
    (tmp_path / "work").mkdir()
    note = tmp_path / "tasks.md"
    note.write_text("- [ ] a | A | python | p1 | 10\n", "utf-8")
    (tmp_path / "sleep.py").write_text(SLEEP)
    (tmp_path / "agents.toml").write_text(
        f"[agents.ada]\ncommand = ['{sys.executable}', '../sleep.py']\n"
        "folder = 'work'\nskills = ['python']\nbudget = 100\n"
    )
    process = subprocess.Popen(
        [sys.executable, "-m", "agent_dispatcher.cli", "tasks.md"],
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        text=True,
    )
    wait_for((tmp_path / "work/started.txt").exists)
    process.send_signal(signal.Signals[name])
    output, _ = process.communicate(timeout=10)
    assert "- a: can start" in output
    assert process.returncode == 1
    assert note.read_text("utf-8") == "- [ ] a | A | python | p1 | 10\n"


def test_example_of_the_readme(tmp_path):
    root = Path(__file__).parent.parent
    shutil.copytree(root / "example", tmp_path / "example")
    result = subprocess.run(
        [sys.executable, "-m", "agent_dispatcher.cli", "tasks.md"],
        cwd=tmp_path / "example",
        capture_output=True,
        text=True,
    )
    readme = (root / "README.md").read_text("utf-8")
    shown = readme.split("```text\n")[1].split("```")[0]

    def without_times(text):
        return re.sub(r"^\d\d:\d\d:\d\d ", "", text, flags=re.MULTILINE)

    assert without_times(result.stdout) == without_times(shown)
    assert (result.returncode, result.stderr) == (1, "")
