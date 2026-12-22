"""Turns the history into numbers."""

import statistics
from dataclasses import asdict, dataclass

from agent_dispatcher.history import History, Outcome

FINISHED = (Outcome.DONE, Outcome.FAILED, Outcome.BLOCKED)


@dataclass(frozen=True, slots=True)
class AgentReport:
    agent: str
    attempts: int
    done: int
    first_try: int
    errors: int
    median_seconds: float | None
    tokens: int
    cost: float | None
    # Attempts without real numbers. Their tokens are not in the total.
    unmeasured: int

    @property
    def success(self) -> float | None:
        return self.done / self.attempts if self.attempts else None


def summarize(history: History) -> list[AgentReport]:
    """One line per agent. Errors of the agent are apart, because they are not about the task."""
    rows = history.query("SELECT * FROM attempts ORDER BY id")
    seen: set[str] = set()
    first_tries: set[int] = set()
    for row in rows:
        if row["outcome"] in FINISHED and row["task"] not in seen:
            seen.add(row["task"])
            first_tries.add(row["id"])
    reports = []
    for agent in dict.fromkeys(row["agent"] for row in rows):
        mine = [row for row in rows if row["agent"] == agent]
        finished = [row for row in mine if row["outcome"] in FINISHED]
        done = [row for row in finished if row["outcome"] == Outcome.DONE]
        measured = [row for row in mine if row["output"] is not None]
        costs = [row["cost"] for row in measured if row["cost"] is not None]
        reports.append(
            AgentReport(
                agent=agent,
                attempts=len(finished),
                done=len(done),
                first_try=sum(row["id"] in first_tries for row in done),
                errors=sum(row["outcome"] == Outcome.AGENT_ERROR for row in mine),
                median_seconds=(
                    statistics.median(row["seconds"] for row in finished) if finished else None
                ),
                tokens=sum(row["input"] + row["output"] for row in measured),
                cost=sum(costs) if costs else None,
                unmeasured=len(finished) - sum(row["output"] is not None for row in finished),
            )
        )
    return reports


def as_table(reports: list[AgentReport]) -> str:
    """The numbers as a Markdown table."""
    lines = [
        "| Agent | Attempts | Done | First try | Agent errors | Median time | Tokens | Cost |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for report in reports:
        success = f"{report.done} ({report.success:.0%})" if report.attempts else "0"
        seconds = "-" if report.median_seconds is None else f"{report.median_seconds:.1f} s"
        tokens = f"{report.tokens:,}" if report.attempts > report.unmeasured else "unknown"
        cost = "unknown" if report.cost is None else f"${report.cost:.4f}"
        cells = (report.agent, report.attempts, success, report.first_try, report.errors)
        lines.append(f"| {' | '.join(map(str, cells))} | {seconds} | {tokens} | {cost} |")
    if missing := sum(report.unmeasured for report in reports):
        lines.append(f"\n{missing} attempts did not say how many tokens they used.")
    return "\n".join(lines)


def as_data(reports: list[AgentReport]) -> list[dict]:
    return [asdict(report) | {"success": report.success} for report in reports]
