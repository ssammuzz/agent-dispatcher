"""Connects the note, the board, the agents and the repository.

Only the main thread touches the board and the note. Each of the other threads
takes care of one attempt.
"""

import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path

from agent_dispatcher.adapters import Usage, read_usage
from agent_dispatcher.board import Agent, Board
from agent_dispatcher.config import ATTEMPT, PROMPT, TASK, AgentConfig, Config
from agent_dispatcher.history import History, Lock, Outcome
from agent_dispatcher.notes import NoteError, Status, Task, parse_note, write_status
from agent_dispatcher.processes import TOO_LONG, Processes
from agent_dispatcher.workspace import Copy, GitError, Workspace

POLL_SECONDS = 1.0
CHECK_CHARACTERS = 3000
CHANGE_CHARACTERS = 6000


@dataclass(frozen=True, slots=True)
class Attempt:
    id: int
    # 1 for the first one of the task.
    number: int
    agent: AgentConfig
    task: Task
    prompt: str
    logs: Path


@dataclass(frozen=True, slots=True)
class Result:
    outcome: Outcome
    problem: str | None = None
    usage: Usage | None = None


class Runner:
    def __init__(self, note: Path, config: Config, say: Callable[[str], None] = print) -> None:
        self.note = note.resolve()
        self.config = config
        self.say = say
        self.board = Board(
            (
                Agent(agent.name, agent.skills, agent.budget, agent.budget_usd, agent.workers)
                for agent in config.agents
            ),
            config.max_attempts,
        )
        self._processes = Processes()
        self._unsaved: dict[str, Status] = {}
        self._note_problem: str | None = None

    def run(self, watch: bool = False) -> None:
        """Work until nothing can start. With ``watch``, wait for new tasks instead."""
        tasks = parse_note(self.note.read_text("utf-8"))
        state = self.config.state
        (state / "logs").mkdir(parents=True, exist_ok=True)
        # The folder can be inside a repository, and it should not be committed.
        (state / ".gitignore").write_text("*\n", "utf-8")
        # An open dashboard takes the lock for an instant to know if someone is working.
        lock = Lock(state / "lock.db", wait=1)
        try:
            self._history = History(state / "history.db")
            self._workspaces = {
                repository: Workspace(repository, self.config.branch, state / "work" / str(number))
                for number, repository in enumerate(
                    dict.fromkeys(agent.repository for agent in self.config.agents)
                )
            }
            for workspace in self._workspaces.values():
                workspace.prepare()
            self._recover(tasks)
            self._work_until_done(watch)
        finally:
            if hasattr(self, "_history"):
                self._history.close()
            lock.free()

    def _recover(self, tasks: list[Task]) -> None:
        """Understand what a crash left halfway, and continue from there."""
        for attempt in self._history.unfinished():
            merged = attempt["outcome"] == Outcome.MERGING and any(
                workspace.has(attempt["commit_id"]) for workspace in self._workspaces.values()
            )
            self._history.finish(attempt["id"], Outcome.DONE if merged else Outcome.INTERRUPTED)
        outcomes = self._history.last_outcomes()
        for task in tasks:
            # The box says "in progress", so the crash came before saving the final status.
            if task.status == Status.RUNNING:
                task.status = {
                    Outcome.DONE: Status.DONE,
                    Outcome.BLOCKED: Status.BLOCKED,
                }.get(outcomes.get(task.id), Status.READY)
                self._unsaved[task.id] = task.status
        self.board.failures = self._history.failures()
        self._update_budgets()
        self.board.sync(tasks)
        self._save_statuses()

    def _work_until_done(self, watch: bool) -> None:
        working: dict[Future, Attempt] = {}
        with ThreadPoolExecutor(sum(agent.workers for agent in self.config.agents)) as pool:
            try:
                while True:
                    self._start_tasks(pool, working)
                    if working:
                        done, _ = wait(working, POLL_SECONDS, FIRST_COMPLETED)
                        for future in done:
                            self._finish(working.pop(future), future.result())
                    elif watch:
                        time.sleep(POLL_SECONDS)
                    else:
                        break
                    self._update_budgets()
                    self._read_note()
            finally:
                self._processes.stop_all()
                for future, attempt in working.items():
                    # Its programs are stopped, so this ends soon. It can still be good news:
                    # the work was already being added to the branch.
                    if future.exception() or future.result().outcome != Outcome.DONE:
                        self._finish(attempt, Result(Outcome.INTERRUPTED, "it was stopped"))
                    else:
                        self._finish(attempt, future.result())
                self._save_statuses()

    def _start_tasks(self, pool: ThreadPoolExecutor, working: dict[Future, Attempt]) -> None:
        for agent in self.config.agents:
            while task := self.board.claim(agent.name, time.monotonic()):
                number = self.board.failures.get(task.id, 0) + 1
                id = self._history.start(task.id, agent.name, task.tokens)
                logs = self.config.state / "logs" / f"{id:05}-{task.id}"
                logs.mkdir()
                attempt = Attempt(id, number, agent, task, self._prompt(task, agent), logs)
                self._unsaved[task.id] = task.status
                self.say(f"{task.id}: {agent.name} started attempt {number}")
                working[pool.submit(self._work, attempt)] = attempt
        self._save_statuses()

    def _prompt(self, task: Task, agent: AgentConfig) -> str:
        """The task and, after a failure, what went wrong. Without it, agents repeat it."""
        prompt = f"{task.title}\n\n{task.details}".strip() + "\n"
        failure = self._history.last_failure(task.id)
        if not failure:
            return prompt
        prompt += f"\nA previous attempt was discarded because {failure['problem']}.\n"
        logs = self.config.state / "logs" / f"{failure['id']:05}-{task.id}"
        if text := _read(logs / "check.log"):
            prompt += f"The end of its output:\n\n{text[-CHECK_CHARACTERS:]}\n"
        text = _read(logs / "change.diff") if agent.show_discarded else ""
        # A long change would cost more to read than to write again.
        if text and len(text) <= CHANGE_CHARACTERS:
            prompt += f"\nThis was the discarded change. It is not in the files now:\n\n{text}\n"
        return prompt

    def _work(self, attempt: Attempt) -> Result:
        """Run the agent on a copy, check the result and add it to the branch."""
        workspace = self._workspaces[attempt.agent.repository]
        try:
            copy = workspace.open(attempt.logs.name)
        except GitError as error:
            return Result(Outcome.AGENT_ERROR, f"Git failed: {error}")
        try:
            return self._work_on(copy, workspace, attempt)
        except (GitError, OSError) as error:
            return Result(Outcome.FAILED, f"something failed: {error}")
        finally:
            workspace.close(copy)

    def _work_on(self, copy: Copy, workspace: Workspace, attempt: Attempt) -> Result:
        agent, logs = attempt.agent, attempt.logs
        deadline = time.monotonic() + self.config.timeout

        def run(command: tuple[str, ...], name: str, text: str = "") -> str | None:
            environment = dict(agent.environment)
            if name == "agent":
                environment |= agent.secrets
            with (logs / f"{name}.log").open("wb") as output:
                errors_path = logs / f"{name}.errors.log" if name == "agent" else None
                errors = errors_path.open("wb") if errors_path else output
                try:
                    return self._processes.run(
                        command, copy.folder, environment, output, errors, deadline, text
                    )
                finally:
                    errors.close()

        def check() -> str | None:
            command = tuple(word.replace(TASK, attempt.task.id) for word in agent.check)
            problem = run(command, "check") if command else None
            return problem and f"the check failed ({problem})"

        if agent.setup and (problem := run(agent.setup, "setup")):
            return Result(Outcome.AGENT_ERROR, f"the setup failed ({problem})")

        in_arguments = any(PROMPT in word for word in agent.command)
        # The prompt goes last, because a task could contain the other words.
        command = tuple(
            word.replace(ATTEMPT, str(attempt.number)).replace(PROMPT, attempt.prompt)
            for word in agent.command
        )
        problem = run(command, "agent", "" if in_arguments else attempt.prompt)
        usage = read_usage(agent.adapter, (logs / "agent.log").read_text("utf-8", "replace"))
        if problem:
            outcome = Outcome.FAILED if problem == TOO_LONG else Outcome.AGENT_ERROR
            return Result(outcome, f"the agent did not finish ({problem})", usage)

        message = f"{attempt.task.title}\n\nTask: {attempt.task.id}"
        if not workspace.commit(copy, message, agent.name):
            return Result(Outcome.FAILED, "the agent changed nothing", usage)
        (logs / "change.diff").write_text(workspace.difference(copy), "utf-8")
        if touched := workspace.changed(copy, agent.protected):
            return Result(Outcome.FAILED, f"the agent changed protected files: {touched}", usage)
        problem = check() or workspace.merge(
            copy, agent.name, check, lambda commit: self._history.merging(attempt.id, commit)
        )
        return Result(Outcome.FAILED if problem else Outcome.DONE, problem, usage)

    def _finish(self, attempt: Attempt, result: Result) -> None:
        task = attempt.task
        outcome = self.board.finish(attempt.agent.name, task.id, result.outcome, time.monotonic())
        self._history.finish(attempt.id, outcome, result.problem, result.usage)
        self._unsaved[task.id] = task.status
        if outcome == Outcome.DONE:
            self.say(f"{task.id}: done")
        elif outcome == Outcome.BLOCKED:
            self.say(f"{task.id}: {result.problem}. Blocked after {self.config.max_attempts} tries")
        else:
            self.say(f"{task.id}: {result.problem}. It will be tried again")

    def _update_budgets(self) -> None:
        spent = self._history.spent()
        for agent in self.board.agents.values():
            agent.spent, agent.spent_usd = spent.get(agent.name, (0, 0.0))

    def _save_statuses(self) -> bool:
        """Write the statuses to the note. If it is not available, keep them for later."""
        try:
            for task_id, status in list(self._unsaved.items()):
                write_status(self.note, task_id, status)
                del self._unsaved[task_id]
        except (OSError, UnicodeDecodeError) as error:
            self._report_note(error)
        return not self._unsaved

    def _read_note(self) -> None:
        """Read the changes. While the note has a mistake, keep the last good version."""
        # With an old status in the note, a finished task would be done again.
        if not self._save_statuses():
            return
        try:
            self.board.sync(parse_note(self.note.read_text("utf-8")))
            self._note_problem = None
        except (NoteError, OSError, UnicodeDecodeError) as error:
            self._report_note(error)

    def _report_note(self, error: Exception) -> None:
        """Say each problem once, because the note is read every second."""
        if str(error) != self._note_problem:
            self._note_problem = str(error)
            self.say(f"The note has a problem, so its changes are ignored: {error}")


def _read(path: Path) -> str:
    return path.read_text("utf-8", "replace").strip() if path.is_file() else ""
