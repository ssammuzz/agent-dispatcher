"""Connects the note, the board and the agents.

Only the main thread touches the board and the note. The other threads wait for
one program each, so no locks are needed here.
"""

import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from pathlib import Path

from agent_dispatcher.board import Agent, Board
from agent_dispatcher.config import PROMPT, AgentConfig, Config
from agent_dispatcher.notes import NoteError, Status, Task, parse_note, write_status
from agent_dispatcher.processes import Processes

POLL_SECONDS = 1.0


class Runner:
    def __init__(self, note: Path, config: Config, say: Callable[[str], None] = print) -> None:
        self.note = note.resolve()
        self.config = config
        self.say = say
        self.board = Board(
            (Agent(agent.name, agent.skills, agent.budget) for agent in config.agents),
            config.max_attempts,
        )
        self._processes = Processes()
        self._unsaved: dict[str, Status] = {}
        self._note_problem: str | None = None

    def run(self, watch: bool = False) -> None:
        """Work until nothing can start. With ``watch``, wait for new tasks instead."""
        self.board.sync(parse_note(self.note.read_text("utf-8")))
        self.config.logs.mkdir(parents=True, exist_ok=True)
        working: dict[Future, str] = {}
        with ThreadPoolExecutor(len(self.config.agents)) as pool:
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
                    self._read_note()
            finally:
                self._processes.stop_all()
                for agent_name in working.values():
                    if task := self.board.cancel(agent_name):
                        self._unsaved[task.id] = task.status
                self._save_statuses()

    def _start_tasks(self, pool: ThreadPoolExecutor, working: dict[Future, str]) -> None:
        for agent in self.config.agents:
            task = self.board.claim(agent.name)
            if not task:
                continue
            attempt = self.board.attempts.get(task.id, 0) + 1
            self._unsaved[task.id] = task.status
            self.say(f"{task.id}: {agent.name} started attempt {attempt}")
            log = self.config.logs / f"{task.id}.{attempt}.log"
            working[pool.submit(self._work, agent, _prompt(task), log)] = agent.name
        self._save_statuses()

    def _work(self, agent: AgentConfig, prompt: str, log: Path) -> str | None:
        """Run the agent and then the check. Return what went wrong, if anything."""
        deadline = time.monotonic() + self.config.timeout
        command = [word.replace(PROMPT, prompt) for word in agent.command]
        text = "" if any(PROMPT in word for word in agent.command) else prompt
        run = self._processes.run
        try:
            with log.open("wb") as output:
                problem = run(command, agent.folder, output, deadline, text)
                if not problem and agent.check:
                    problem = run(agent.check, agent.folder, output, deadline, "")
                    problem = problem and f"the check failed: {problem}"
                if problem and agent.cleanup:
                    run(agent.cleanup, agent.folder, output, time.monotonic() + 60, "")
        except OSError as error:
            return f"cannot run: {error}"
        return problem

    def _finish(self, agent_name: str, problem: str | None) -> None:
        task = self.board.finish(agent_name, succeeded=problem is None)
        self._unsaved[task.id] = task.status
        if not problem:
            self.say(f"{task.id}: done")
        elif task.status == Status.BLOCKED:
            self.say(f"{task.id}: {problem}. Blocked after {self.config.max_attempts} attempts")
        else:
            self.say(f"{task.id}: {problem}. It will be tried again")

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


def _prompt(task: Task) -> str:
    return f"{task.title}\n\n{task.details}".strip() + "\n"
