"""Remembers every attempt in a SQLite file, to recover from a crash and to measure."""

import sqlite3
import threading
import time
from enum import StrEnum
from pathlib import Path

from agent_dispatcher.adapters import Usage

SCHEMA = """
CREATE TABLE IF NOT EXISTS attempts (
    id          INTEGER PRIMARY KEY,
    task        TEXT NOT NULL,
    agent       TEXT NOT NULL,
    started_at  REAL NOT NULL,
    seconds     REAL,
    outcome     TEXT NOT NULL,
    problem     TEXT,
    estimate    INTEGER NOT NULL,
    input       INTEGER,
    cached      INTEGER,
    output      INTEGER,
    cost        REAL,
    commit_id   TEXT
);
CREATE INDEX IF NOT EXISTS attempts_by_task ON attempts (task, id);
"""


class Outcome(StrEnum):
    RUNNING = "running"
    MERGING = "merging"
    DONE = "done"
    FAILED = "failed"
    # The last failed attempt of a task.
    BLOCKED = "blocked"
    # The agent did not work, so it says nothing about the task.
    AGENT_ERROR = "agent error"
    INTERRUPTED = "interrupted"


class History:
    def __init__(self, path: Path) -> None:
        # One connection for every thread, used by one at a time.
        self._lock = threading.Lock()
        self._database = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._database.row_factory = sqlite3.Row
        self._database.execute("PRAGMA journal_mode = WAL")
        self._database.executescript(SCHEMA)

    def close(self) -> None:
        self._database.close()

    def query(self, sql: str, *values: object) -> list[sqlite3.Row]:
        with self._lock:
            return self._database.execute(sql, values).fetchall()

    def start(self, task: str, agent: str, estimate: int) -> int:
        [row] = self.query(
            "INSERT INTO attempts (task, agent, started_at, outcome, estimate)"
            " VALUES (?, ?, ?, ?, ?) RETURNING id",
            *(task, agent, time.time(), Outcome.RUNNING, estimate),
        )
        return row["id"]

    def merging(self, attempt: int, commit: str) -> None:
        """Say what is about to be merged, so a crash in the middle can be understood."""
        self.query(
            "UPDATE attempts SET outcome = ?, commit_id = ? WHERE id = ?",
            *(Outcome.MERGING, commit, attempt),
        )

    def finish(
        self,
        attempt: int,
        outcome: Outcome,
        problem: str | None = None,
        usage: Usage | None = None,
    ) -> None:
        used = (usage.input, usage.cached, usage.output, usage.cost) if usage else (None,) * 4
        self.query(
            "UPDATE attempts SET outcome = ?, problem = ?, input = ?, cached = ?, output = ?,"
            " cost = ?, seconds = ? - started_at WHERE id = ?",
            *(outcome, problem, *used, time.time(), attempt),
        )

    def unfinished(self) -> list[sqlite3.Row]:
        """The attempts that a crash left halfway."""
        return self.query(
            "SELECT * FROM attempts WHERE outcome IN (?, ?)", Outcome.RUNNING, Outcome.MERGING
        )

    def last_outcomes(self) -> dict[str, Outcome]:
        rows = self.query(
            "SELECT task, outcome FROM attempts WHERE id IN (SELECT max(id) FROM attempts"
            " GROUP BY task)"
        )
        return {row["task"]: Outcome(row["outcome"]) for row in rows}

    def failures(self) -> dict[str, int]:
        """Failed attempts of each task since it was last done or blocked."""
        rows = self.query(
            "SELECT task, count(*) AS failures FROM attempts AS a WHERE outcome = ?"
            " AND id > (SELECT coalesce(max(id), 0) FROM attempts"
            "           WHERE task = a.task AND outcome IN (?, ?)) GROUP BY task",
            *(Outcome.FAILED, Outcome.DONE, Outcome.BLOCKED),
        )
        return {row["task"]: row["failures"] for row in rows}

    def last_failure(self, task: str) -> sqlite3.Row | None:
        """The last failed attempt, unless the task was done after it."""
        rows = self.query(
            "SELECT * FROM attempts WHERE task = ? AND outcome IN (?, ?, ?)"
            " ORDER BY id DESC LIMIT 1",
            *(task, Outcome.FAILED, Outcome.BLOCKED, Outcome.DONE),
        )
        return rows[0] if rows and rows[0]["outcome"] != Outcome.DONE else None

    def spent(self, hours: float = 24) -> dict[str, tuple[int, float]]:
        """Tokens and dollars per agent. Without a real number, the estimate counts.

        An agent that could not even start is the exception: it used nothing.
        """
        rows = self.query(
            "SELECT agent, sum(coalesce(input + output, iif(outcome = ?, 0, estimate))) AS tokens,"
            " sum(coalesce(cost, 0)) AS cost FROM attempts"
            " WHERE started_at > ? AND outcome NOT IN (?, ?) GROUP BY agent",
            Outcome.AGENT_ERROR,
            time.time() - hours * 3600,
            *(Outcome.RUNNING, Outcome.MERGING),
        )
        return {row["agent"]: (row["tokens"], row["cost"]) for row in rows}


class AlreadyRunning(Exception):
    """Another dispatcher is using the same folder."""


class Lock:
    """Lets one dispatcher work at a time. The system frees it if the program dies."""

    def __init__(self, path: Path, wait: float = 0) -> None:
        self._database = sqlite3.connect(path, timeout=wait, isolation_level=None)
        try:
            self._database.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError:
            self._database.close()
            raise AlreadyRunning("another dispatcher is already running with this file") from None

    def free(self) -> None:
        self._database.close()
