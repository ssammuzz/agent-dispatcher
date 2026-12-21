"""Decides which task each agent does next. It runs nothing and reads no files."""

from collections.abc import Iterable
from dataclasses import dataclass

from agent_dispatcher.notes import Status, Task


@dataclass(slots=True)
class Agent:
    name: str
    skills: frozenset[str]
    budget: int
    spent: int = 0
    task: Task | None = None


class Board:
    def __init__(self, agents: Iterable[Agent], max_attempts: int = 3) -> None:
        self.agents = {agent.name: agent for agent in agents}
        self.max_attempts = max_attempts
        self.tasks: dict[str, Task] = {}
        self.attempts: dict[str, int] = {}

    def sync(self, tasks: Iterable[Task]) -> None:
        """Take the tasks from the note, which is right about all but the running ones."""
        running = {agent.task.id: agent.task for agent in self.agents.values() if agent.task}
        previous, self.tasks = self.tasks, {}
        for task in tasks:
            if task.id in running:
                self.tasks[task.id] = running[task.id]
                continue
            self.tasks[task.id] = task
            before = previous.get(task.id)
            if before and before.status == Status.BLOCKED and task.status == Status.READY:
                self.attempts[task.id] = 0

    def claim(self, agent_name: str) -> Task | None:
        """Give the agent its next task, or None if there is nothing for it."""
        agent = self.agents[agent_name]
        if agent.task:
            return None
        options = [task for task in self.tasks.values() if self._can_start(agent, task)]
        if not options:
            return None
        # On a tie, min() keeps the first one, so the order of the note decides.
        agent.task = min(options, key=lambda task: task.priority)
        agent.task.status = Status.RUNNING
        return agent.task

    def finish(self, agent_name: str, succeeded: bool) -> Task:
        """Release the agent and return its task with the new status."""
        agent = self.agents[agent_name]
        task, agent.task = agent.task, None
        if task is None:
            raise ValueError(f"{agent_name} has no task")
        # A failed attempt costs as much as a good one.
        agent.spent += task.tokens
        self.attempts[task.id] = self.attempts.get(task.id, 0) + 1
        if succeeded:
            task.status = Status.DONE
        elif self.attempts[task.id] < self.max_attempts:
            task.status = Status.READY
        else:
            task.status = Status.BLOCKED
        return task

    def cancel(self, agent_name: str) -> Task | None:
        """Release the agent without counting the attempt."""
        agent = self.agents[agent_name]
        task, agent.task = agent.task, None
        if task:
            task.status = Status.READY
        return task

    def why_not(self, task: Task) -> str:
        """Why nobody can take a task that is ready."""
        pending = [name for name in task.after if self.tasks[name].status != Status.DONE]
        if pending:
            return f"waits for {', '.join(pending)}"
        skilled = [agent for agent in self.agents.values() if task.skill in agent.skills]
        if not skilled:
            return f"no agent has the skill {task.skill!r}"
        if not any(agent.spent + task.tokens <= agent.budget for agent in skilled):
            return "no agent has enough budget left"
        return "can start"

    def _can_start(self, agent: Agent, task: Task) -> bool:
        return (
            task.status == Status.READY
            and task.skill in agent.skills
            and agent.spent + task.tokens <= agent.budget
            and all(self.tasks[name].status == Status.DONE for name in task.after)
        )
