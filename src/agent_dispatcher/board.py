"""Decides which task each agent does next. It runs nothing and reads no files."""

from collections.abc import Iterable
from dataclasses import dataclass, field

from agent_dispatcher.history import Outcome
from agent_dispatcher.notes import Status, Task

# After this many errors in a row, an agent rests before trying again.
ERRORS_TO_PAUSE = 3
PAUSE_SECONDS = 15 * 60


@dataclass(slots=True)
class Agent:
    name: str
    skills: frozenset[str]
    budget: int
    budget_usd: float | None = None
    workers: int = 1
    spent: int = 0
    spent_usd: float = 0.0
    errors: int = 0
    paused_until: float = 0.0
    tasks: dict[str, Task] = field(default_factory=dict)

    def can_pay(self, task: Task) -> bool:
        reserved = sum(running.tokens for running in self.tasks.values())
        return self.spent + reserved + task.tokens <= self.budget and (
            self.budget_usd is None or self.spent_usd < self.budget_usd
        )


class Board:
    def __init__(self, agents: Iterable[Agent], max_attempts: int = 3) -> None:
        self.agents = {agent.name: agent for agent in agents}
        self.max_attempts = max_attempts
        self.tasks: dict[str, Task] = {}
        self.failures: dict[str, int] = {}

    def sync(self, tasks: Iterable[Task]) -> None:
        """Take the tasks from the note, which is right about all but the running ones."""
        running = {id: task for agent in self.agents.values() for id, task in agent.tasks.items()}
        previous, self.tasks = self.tasks, {}
        for task in tasks:
            if task.status == Status.RUNNING:
                task.status = Status.READY  # Someone wrote it by hand: nobody is working on it.
            self.tasks[task.id] = running.get(task.id, task)
            before = previous.get(task.id)
            if before and before.status == Status.BLOCKED and task.status == Status.READY:
                self.failures[task.id] = 0

    def claim(self, agent_name: str, now: float) -> Task | None:
        """Give the agent its next task, or None if there is nothing for it."""
        agent = self.agents[agent_name]
        if len(agent.tasks) >= agent.workers or now < agent.paused_until:
            return None
        options = [task for task in self.tasks.values() if self._can_do(agent, task)]
        if not options:
            return None
        # On a tie, min() keeps the first one, so the order of the note decides.
        task = min(options, key=lambda task: task.priority)
        task.status = Status.RUNNING
        agent.tasks[task.id] = task
        return task

    def finish(self, agent_name: str, task_id: str, outcome: Outcome, now: float) -> Outcome:
        """Release the task. A failure that was the last chance comes back as blocked."""
        agent = self.agents[agent_name]
        task = agent.tasks.pop(task_id)
        task.status = Status.READY
        if outcome == Outcome.AGENT_ERROR:
            agent.errors += 1
            if agent.errors >= ERRORS_TO_PAUSE:
                agent.errors = 0
                agent.paused_until = now + PAUSE_SECONDS
        elif outcome == Outcome.DONE:
            agent.errors = 0
            task.status = Status.DONE
        elif outcome == Outcome.FAILED:
            agent.errors = 0
            self.failures[task_id] = self.failures.get(task_id, 0) + 1
            if self.failures[task_id] >= self.max_attempts:
                task.status = Status.BLOCKED
                return Outcome.BLOCKED
        return outcome

    def why_not(self, task: Task, now: float) -> str:
        """Why nobody can take a task that is ready."""
        pending = [name for name in task.after if self.tasks[name].status != Status.DONE]
        if pending:
            return f"waits for {', '.join(pending)}"
        skilled = [agent for agent in self.agents.values() if task.skill in agent.skills]
        if not skilled:
            return f"no agent has the skill {task.skill!r}"
        able = [agent for agent in skilled if agent.can_pay(task)]
        if not able:
            return "no agent has enough budget left today"
        if all(now < agent.paused_until for agent in able):
            return f"{able[0].name} is not working"
        return "can start"

    def _can_do(self, agent: Agent, task: Task) -> bool:
        return (
            task.status == Status.READY
            and task.skill in agent.skills
            and agent.can_pay(task)
            and all(self.tasks[name].status == Status.DONE for name in task.after)
        )
