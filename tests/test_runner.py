"""Runs real programs on a real repository. The agents are short scripts, not AI models."""

import json
import os
import signal
import subprocess
import sys
import threading
import time

import pytest
from conftest import git

from agent_dispatcher.adapters import CUSTOM
from agent_dispatcher.board import ERRORS_TO_PAUSE
from agent_dispatcher.config import AgentConfig, Config
from agent_dispatcher.history import AlreadyRunning, History, Outcome
from agent_dispatcher.notes import write_status
from agent_dispatcher.runner import Runner
from agent_dispatcher.workspace import Workspace

TASK_A = "- [ ] a | A | python | p1 | 10\n"
TASK_B = "- [ ] b | B | python | p1 | 10\n"

SAVE_PROMPT = "import sys; open('prompt.txt', 'wb').write(sys.stdin.buffer.read())"
# Each run writes a file with another name, so that two of them never conflict.
WRITE = "import os; open(os.path.basename(os.getcwd()) + '.txt', 'w').write('done')"


@pytest.fixture
def setup(repository, tmp_path):
    """Build a runner. ``said`` collects its messages. {shared} is a folder for the scripts."""
    shared = tmp_path / "shared"
    shared.mkdir()

    def python(script):
        return (sys.executable, "-c", script.replace("{shared}", shared.as_posix()))

    def setup(note, *scripts, check="", timeout=30.0, max_attempts=3, arguments=(), **settings):
        path = tmp_path / "tasks.md"
        path.write_text(note, "utf-8")
        settings = {"budget": 1_000_000, "budget_usd": None, "workers": 1} | settings
        agents = tuple(
            AgentConfig(
                name=f"agent-{number}",
                adapter=CUSTOM,
                command=(*python(script), *arguments),
                repository=repository,
                skills=frozenset({"python"}),
                environment=dict(os.environ),
                check=(*python(check), "{task}") if check else (),
                **settings,
            )
            for number, script in enumerate(scripts)
        )
        config = Config(agents, timeout, max_attempts, "agents", tmp_path / "state")
        said = []
        return Runner(path, config, said.append), path, said

    setup.shared = shared
    return setup


def result(repository, name):
    return git(repository, "show", f"agents:{name}")


def rows(tmp_path, columns="task, outcome"):
    history = History(tmp_path / "state" / "history.db")
    found = [tuple(row) for row in history.query(f"SELECT {columns} FROM attempts ORDER BY id")]
    history.close()
    return found


def wait_for(condition):
    deadline = time.monotonic() + 20
    while not condition():
        assert time.monotonic() < deadline, "it took too long"
        time.sleep(0.02)


def test_agent_reads_the_task_and_the_note_is_ticked(setup, repository):
    note = "- [ ] a | Añadir ñandú | python | p1 | 10\n    Two\n    lines.\n"
    runner, path, said = setup(note, SAVE_PROMPT)
    runner.run()
    assert result(repository, "prompt.txt") == "Añadir ñandú\n\nTwo\nlines."
    assert path.read_text("utf-8") == note.replace("[ ]", "[x]")
    assert said == ["a: agent-0 started attempt 1", "a: done"]
    assert git(repository, "log", "-1", "--format=%s|%b", "agents") == "Añadir ñandú|Task: a"
    assert not (repository / "prompt.txt").exists()


def test_prompt_can_be_an_argument(setup, repository):
    script = "import sys; open('prompt.txt', 'w').write(sys.argv[1])"
    note = '- [ ] a | Say "hi" & $HOME | python | p1 | 10'
    runner, *_ = setup(note, script, arguments=["{prompt}"])
    runner.run()
    assert result(repository, "prompt.txt") == 'Say "hi" & $HOME'


def test_agent_can_know_the_number_of_the_attempt(setup, repository):
    script = "import sys; open('a.txt', 'w').write(' '.join(sys.argv[1:]))"
    note = "- [ ] a | About {attempt} | python | p1 | 10"
    check = "assert open('a.txt').read().startswith('seed=2')"
    runner, *_ = setup(note, script, check=check, arguments=["seed={attempt}", "{prompt}"])
    runner.run()
    assert result(repository, "a.txt").startswith("seed=2 About {attempt}")


def test_a_failed_check_is_explained_to_the_next_attempt(setup, repository):
    """The agent always says that it finished, and only does it right when it is told."""
    script = (
        "import sys, os, pathlib; prompt = sys.stdin.read()\n"
        "pathlib.Path('{shared}', os.path.basename(os.getcwd())).write_text(prompt)\n"
        "told = 'Use a capital letter' in prompt\n"
        "open('a.txt', 'w').write('Hello' if told else 'hello')"
    )
    check = (
        "import sys; assert sys.argv[1] == 'a'\n"
        "sys.exit(0 if open('a.txt').read() == 'Hello' else 'Use a capital letter')"
    )
    runner, path, said = setup(TASK_A, script, check=check)
    runner.run()
    assert said == [
        "a: agent-0 started attempt 1",
        "a: the check failed (exit code 1). It will be tried again",
        "a: agent-0 started attempt 2",
        "a: done",
    ]
    assert result(repository, "a.txt") == "Hello"
    first, second = (path.read_text() for path in sorted(setup.shared.iterdir()))
    assert "discarded" not in first
    assert "the check failed (exit code 1)" in second
    assert "+hello" in second
    # Nothing of the failed attempt reached the branch.
    assert git(repository, "rev-list", "--count", "agents") == "2"


def test_a_long_change_is_not_repeated_to_the_next_attempt(setup):
    script = (
        "import sys, os, pathlib\n"
        "pathlib.Path('{shared}', os.path.basename(os.getcwd())).write_text(sys.stdin.read())\n"
        "open('a.txt', 'w').write('hello\\n' * 2000)"
    )
    runner, *_ = setup(TASK_A, script, check="raise SystemExit('Too long')", max_attempts=2)
    runner.run()
    _, second = (path.read_text() for path in sorted(setup.shared.iterdir()))
    assert "Too long" in second
    assert "hello" not in second


def test_an_agent_can_try_again_without_seeing_its_change(setup):
    """A small model copies it again, with the same mistake."""
    script = (
        "import sys, os, pathlib\n"
        "pathlib.Path('{shared}', os.path.basename(os.getcwd())).write_text(sys.stdin.read())\n"
        "open('a.txt', 'w').write('hello')"
    )
    check = "raise SystemExit('Use a capital letter')"
    runner, *_ = setup(TASK_A, script, check=check, max_attempts=2, show_discarded=False)
    runner.run()
    _, second = (path.read_text() for path in sorted(setup.shared.iterdir()))
    assert "Use a capital letter" in second
    assert "hello" not in second


def test_task_is_blocked_and_the_next_one_waits(setup, tmp_path):
    note = TASK_A + "- [ ] b | B | python | p1 | 10 | after: a\n"
    runner, path, said = setup(note, "print('I changed nothing')", max_attempts=2)
    runner.run()
    assert said[-1] == "a: the agent changed nothing. Blocked after 2 tries"
    assert path.read_text("utf-8") == note.replace("[ ] a", "[!] a")
    assert rows(tmp_path) == [("a", "failed"), ("a", "blocked")]


def test_agent_that_does_not_work_is_paused_and_the_task_stays_ready(setup, tmp_path):
    runner, path, said = setup(TASK_A, "raise SystemExit('log in first')", max_attempts=1)
    runner.run()
    assert len(said) == ERRORS_TO_PAUSE * 2
    assert said[-1] == "a: the agent did not finish (exit code 1). It will be tried again"
    assert path.read_text("utf-8") == TASK_A
    assert rows(tmp_path) == [("a", "agent error")] * ERRORS_TO_PAUSE
    [log] = (tmp_path / "state/logs").glob("*1-a/agent.errors.log")
    assert log.read_text().strip() == "log in first"


def test_protected_files_cannot_change(setup, repository):
    script = "open('README.md', 'w').write('The tests pass!')"
    runner, _, said = setup(TASK_A, script, max_attempts=1, protected=("README.md",))
    runner.run()
    assert "protected files: README.md" in said[-1]
    assert result(repository, "README.md") == "Start"


def test_only_the_agent_gets_the_secrets(setup, repository):
    """The check runs what the agent wrote, and that code could send a key somewhere."""
    show = "import os; print(os.environ.get('KEY'))"
    script = f"{show}\n{WRITE}"
    prepare = (sys.executable, "-c", show)
    runner, *_ = setup(TASK_A, script, check=show, setup=prepare, secrets={"KEY": "abc"})
    runner.run()
    [logs] = (runner.config.state / "logs").iterdir()
    texts = {
        name: (logs / f"{name}.log").read_text().strip() for name in ("setup", "agent", "check")
    }
    assert texts == {"setup": "None", "agent": "abc", "check": "None"}


def test_setup_runs_before_the_agent(setup, repository):
    runner, *_ = setup(TASK_A, "open('b.txt', 'w').write(open('a.txt').read())")
    prepare = (sys.executable, "-c", "open('a.txt', 'w').write('ready')")
    agent = runner.config.agents[0]
    object.__setattr__(agent, "setup", prepare)
    runner.run()
    assert result(repository, "b.txt") == "ready"


def test_tokens_that_the_agent_reports_are_saved(setup, tmp_path):
    usage = json.dumps({"usage": {"input": 7, "output": 3, "cost": 0.5}})
    runner, *_ = setup(TASK_A, f"{WRITE}; print({usage!r})")
    runner.run()
    assert rows(tmp_path, "input, cached, output, cost, estimate") == [(7, 0, 3, 0.5, 10)]


def test_budget_of_the_day_is_remembered_by_the_next_run(setup, tmp_path):
    usage = json.dumps({"usage": {"input": 95, "output": 0}})
    script = f"{WRITE}; print({usage!r})"
    runner, *_ = setup(TASK_A, script, budget=100)
    runner.run()
    runner, path, said = setup(TASK_B, script, budget=100)
    runner.run()
    assert said == []
    assert "budget" in runner.board.why_not(runner.board.tasks["b"], 0)


@pytest.mark.parametrize("agents", [{"scripts": 2, "workers": 1}, {"scripts": 1, "workers": 2}])
def test_agents_work_at_the_same_time_and_their_work_is_joined(setup, repository, agents):
    """Each one waits for the other, so in turns they would never finish."""
    script = (
        "import os, pathlib, time\n"
        "name = os.path.basename(os.getcwd())\n"
        "pathlib.Path('{shared}', name).touch()\n"
        "while len(os.listdir('{shared}')) < 2: time.sleep(0.02)\n"
        "open(name + '.txt', 'w').write('done')"
    )
    scripts = [script] * agents["scripts"]
    runner, path, _ = setup(TASK_A + TASK_B, *scripts, timeout=20, workers=agents["workers"])
    runner.run()
    assert path.read_text("utf-8").count("[x]") == 2
    names = git(repository, "ls-tree", "--name-only", "agents").split()
    assert len([name for name in names if name.endswith(".txt")]) == 2


def test_slow_agent_is_stopped_with_its_children(setup, tmp_path):
    child = "import time; time.sleep(2); open('{shared}/child.txt', 'w').close()"
    script = (
        "import subprocess, sys, time\n"
        f'subprocess.Popen([sys.executable, "-c", "{child}"])\n'
        "time.sleep(60)"
    )
    runner, _, said = setup(TASK_A, script, timeout=1, max_attempts=1)
    start = time.monotonic()
    runner.run()
    assert time.monotonic() - start < 10
    assert said[-1] == "a: the agent did not finish (it took too long). Blocked after 1 tries"
    time.sleep(2)
    assert not (setup.shared / "child.txt").exists()


WAIT = (
    "import pathlib, time\n"
    "while not pathlib.Path('{shared}/go').exists(): time.sleep(0.02)\n" + WRITE
)


def in_background(runner, watch=False):
    worker = threading.Thread(target=runner.run, args=[watch], daemon=True)
    worker.start()
    return worker


def add(note, text):
    """Windows does not open the note in the instant when the dispatcher replaces it."""

    def written():
        try:
            with note.open("a", encoding="utf-8") as file:
                file.write(text)
        except PermissionError:
            return False
        return True

    wait_for(written)


def test_new_tasks_are_taken_while_it_runs(setup):
    runner, path, _ = setup(TASK_A, WAIT)
    worker = in_background(runner)
    wait_for(lambda: "[/] a" in path.read_text("utf-8"))
    add(path, TASK_B)
    (setup.shared / "go").touch()
    worker.join(20)
    assert path.read_text("utf-8").count("[x]") == 2


def test_mistake_in_the_note_does_not_stop_the_work(setup):
    runner, path, said = setup(TASK_A, WAIT)
    worker = in_background(runner)
    wait_for(lambda: "[/] a" in path.read_text("utf-8"))
    add(path, "- [ ] b | half written\n")
    wait_for(lambda: any("line 2" in message for message in said))
    (setup.shared / "go").touch()
    worker.join(20)
    assert "[x] a" in path.read_text("utf-8")
    assert sum("line 2" in message for message in said) == 1


def test_finished_task_is_not_repeated_if_its_status_cannot_be_saved(setup, tmp_path, monkeypatch):
    runner, path, said = setup(TASK_A, WRITE)
    failures = iter([False, True, True])  # Saving [/] works, and saving [x] fails twice.

    def sometimes(*arguments):
        if next(failures, False):
            raise PermissionError("the note is in use")
        return write_status(*arguments)

    monkeypatch.setattr("agent_dispatcher.runner.write_status", sometimes)
    in_background(runner, watch=True)
    wait_for(lambda: "[x] a" in path.read_text("utf-8"))
    assert rows(tmp_path) == [("a", "done")]
    assert sum("in use" in message for message in said) == 1
    runner._processes.stop_all()


def test_work_that_is_being_added_when_it_stops_is_kept(setup, tmp_path, monkeypatch):
    runner, path, said = setup(TASK_A, WRITE)
    merging, stopped = threading.Event(), threading.Event()
    merge = Workspace.merge

    def slow_merge(*arguments):
        merging.set()
        stopped.wait(20)
        return merge(*arguments)

    def stop(*_arguments):
        assert merging.wait(20)
        threading.Timer(0.2, stopped.set).start()
        raise KeyboardInterrupt

    monkeypatch.setattr(Workspace, "merge", slow_merge)
    monkeypatch.setattr("agent_dispatcher.runner.wait", stop)
    with pytest.raises(KeyboardInterrupt):
        runner.run()
    assert rows(tmp_path) == [("a", "done")]
    assert "[x] a" in path.read_text("utf-8")


def test_two_dispatchers_cannot_use_the_same_folder(setup):
    runner, path, _ = setup(TASK_A, WAIT)
    worker = in_background(runner)
    wait_for(lambda: "[/] a" in path.read_text("utf-8"))
    with pytest.raises(AlreadyRunning):
        Runner(path, runner.config).run()
    (setup.shared / "go").touch()
    worker.join(20)


class TestRecovery:
    """Each test builds what a crash leaves, and runs the dispatcher again."""

    @pytest.fixture
    def crashed(self, setup, repository, tmp_path):
        state = tmp_path / "state"
        state.mkdir()
        self.history = History(state / "history.db")
        self.workspace = Workspace(repository, "agents", state / "work" / "0")
        self.workspace.prepare()
        yield setup
        self.history.close()

    def test_attempt_in_the_middle_starts_again(self, crashed, tmp_path):
        self.history.start("a", "agent-0", 10)
        copy = self.workspace.open("00001-a")
        runner, path, said = crashed(TASK_A.replace("[ ]", "[/]"), WRITE, max_attempts=1)
        runner.run()
        assert rows(tmp_path) == [("a", "interrupted"), ("a", "done")]
        assert "[x]" in path.read_text("utf-8")
        assert not copy.folder.exists()

    def test_work_that_was_added_is_not_done_again(self, crashed, tmp_path):
        attempt = self.history.start("a", "agent-0", 10)
        copy = self.workspace.open("00001-a")
        (copy.folder / "a.txt").write_text("", "utf-8")
        self.workspace.commit(copy, "A", "agent-0")
        merging = lambda commit: self.history.merging(attempt, commit)  # noqa: E731
        self.workspace.merge(copy, "agent-0", lambda: None, merging)
        runner, path, said = crashed(TASK_A.replace("[ ]", "[/]"), WRITE)
        runner.run()
        assert said == []
        assert rows(tmp_path) == [("a", "done")]
        assert "[x]" in path.read_text("utf-8")

    def test_work_that_was_not_added_yet_starts_again(self, crashed, tmp_path):
        attempt = self.history.start("a", "agent-0", 10)
        copy = self.workspace.open("00001-a")
        (copy.folder / "a.txt").write_text("", "utf-8")
        self.workspace.commit(copy, "A", "agent-0")
        self.history.merging(attempt, git(copy.folder, "rev-parse", "HEAD"))
        runner, *_ = crashed(TASK_A.replace("[ ]", "[/]"), WRITE)
        runner.run()
        assert rows(tmp_path) == [("a", "interrupted"), ("a", "done")]

    @pytest.mark.parametrize(("outcome", "box"), [(Outcome.DONE, "[x]"), (Outcome.BLOCKED, "[!]")])
    def test_status_that_did_not_reach_the_note_is_written(self, crashed, outcome, box):
        self.history.finish(self.history.start("a", "agent-0", 10), outcome)
        runner, path, said = crashed(TASK_A.replace("[ ]", "[/]"), WRITE)
        runner.run()
        assert said == []
        assert path.read_text("utf-8") == TASK_A.replace("[ ]", box)

    def test_failed_attempts_are_remembered(self, crashed):
        self.history.finish(self.history.start("a", "agent-0", 10), Outcome.FAILED, "it was late")
        runner, path, said = crashed(TASK_A, "print('nothing')", max_attempts=2)
        runner.run()
        assert said[0] == "a: agent-0 started attempt 2"
        assert "[!]" in path.read_text("utf-8")

    def test_a_person_can_ask_for_a_finished_task_again(self, crashed):
        self.history.finish(self.history.start("a", "agent-0", 10), Outcome.DONE)
        runner, path, said = crashed(TASK_A, WRITE)
        runner.run()
        assert said[0] == "a: agent-0 started attempt 1"


@pytest.mark.skipif(os.name == "nt", reason="Windows cannot send this signal to one program")
@pytest.mark.parametrize("name", ["SIGINT", "SIGTERM", "SIGKILL"])
def test_stopping_the_program(repository, tmp_path, name):
    """The task is free again, even if the program dies without a chance to say goodbye."""
    note = tmp_path / "tasks.md"
    note.write_text(TASK_A, "utf-8")
    started = tmp_path / "started"
    (tmp_path / "agent.py").write_text(
        f"import pathlib, time\nfirst = not pathlib.Path({str(started)!r}).exists()\n"
        f"pathlib.Path({str(started)!r}).touch()\n"
        "if first: time.sleep(60)\n"
        "pathlib.Path('a.txt').touch()"
    )
    (tmp_path / "agents.toml").write_text(
        f"[agents.ada]\ncommand = [{json.dumps(sys.executable)}, '{{folder}}/agent.py']\n"
        "repository = 'repository'\nskills = ['python']\ntokens_per_day = 100\n"
    )
    command = [sys.executable, "-m", "agent_dispatcher.cli", "run"]
    process = subprocess.Popen(command, cwd=tmp_path, stdout=subprocess.PIPE, text=True)
    wait_for(started.exists)
    process.send_signal(signal.Signals[name])
    output, _ = process.communicate(timeout=10)
    if name != "SIGKILL":
        assert "- a: can start" in output
        assert process.returncode == 1
        assert note.read_text("utf-8") == TASK_A
        assert not list((tmp_path / ".agent-dispatcher/work/0").iterdir())
    again = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True)
    assert again.returncode == 0, again.stdout + again.stderr
    assert "[x]" in note.read_text("utf-8")
    assert "a.txt" in git(repository, "ls-tree", "--name-only", "agents")
