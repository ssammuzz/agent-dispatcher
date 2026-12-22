import sqlite3
import time

import pytest

from agent_dispatcher.adapters import Usage
from agent_dispatcher.history import AlreadyRunning, History, Lock, Outcome
from agent_dispatcher.report import as_table, summarize


@pytest.fixture
def history(tmp_path):
    history = History(tmp_path / "history.db")
    yield history
    history.close()


def add(history, task, outcome, usage=None, agent="ada", estimate=100):
    attempt = history.start(task, agent, estimate)
    history.finish(attempt, outcome, "a reason", usage)
    return attempt


def test_failures_start_again_after_done_or_blocked(history):
    assert history.failures() == {}
    add(history, "a", Outcome.FAILED)
    add(history, "a", Outcome.AGENT_ERROR)
    add(history, "a", Outcome.INTERRUPTED)
    add(history, "a", Outcome.FAILED)
    add(history, "b", Outcome.FAILED)
    assert history.failures() == {"a": 2, "b": 1}
    add(history, "a", Outcome.BLOCKED)
    assert history.failures() == {"b": 1}
    add(history, "a", Outcome.FAILED)
    add(history, "b", Outcome.DONE)
    assert history.failures() == {"a": 1}


def test_last_failure_ignores_other_outcomes_and_ends_when_done(history):
    assert history.last_failure("a") is None
    failed = add(history, "a", Outcome.FAILED)
    add(history, "a", Outcome.AGENT_ERROR)
    assert history.last_failure("a")["id"] == failed
    add(history, "a", Outcome.DONE)
    assert history.last_failure("a") is None


def test_spent_uses_real_numbers_and_the_estimate_when_there_are_none(history):
    add(history, "a", Outcome.DONE, Usage(input=70, cached=50, output=5, cost=0.25))
    add(history, "a", Outcome.FAILED, Usage(input=20, output=5))
    add(history, "a", Outcome.FAILED)
    # An agent that could not start used nothing.
    add(history, "a", Outcome.AGENT_ERROR)
    add(history, "a", Outcome.AGENT_ERROR, Usage(input=1, output=1))
    # The board already reserves what is running.
    history.start("a", "ada", 100)
    assert history.spent() == {"ada": (100 + 100 + 2, 0.25)}


def test_spent_forgets_what_is_older_than_a_day(history):
    old = add(history, "a", Outcome.DONE)
    history.query("UPDATE attempts SET started_at = ? WHERE id = ?", time.time() - 90_000, old)
    assert history.spent() == {}


def test_a_crash_leaves_attempts_to_understand(history, tmp_path):
    running = history.start("a", "ada", 1)
    merging = history.start("b", "ada", 1)
    history.merging(merging, "abc")
    add(history, "c", Outcome.DONE)
    again = History(tmp_path / "history.db")
    rows = [(row["id"], row["outcome"], row["commit_id"]) for row in again.unfinished()]
    again.close()
    assert rows == [(running, "running", None), (merging, "merging", "abc")]


def test_only_one_dispatcher_at_a_time(tmp_path):
    first = Lock(tmp_path / "lock.db")
    with pytest.raises(AlreadyRunning):
        Lock(tmp_path / "lock.db")
    first.free()
    Lock(tmp_path / "lock.db").free()


def test_report(history):
    usage = Usage(input=1_000, output=200, cost=0.5)
    add(history, "a", Outcome.FAILED, usage)
    add(history, "a", Outcome.DONE, usage)
    add(history, "b", Outcome.AGENT_ERROR)
    add(history, "b", Outcome.DONE)
    add(history, "c", Outcome.INTERRUPTED)
    add(history, "c", Outcome.DONE, usage, agent="bob")
    history.query("UPDATE attempts SET seconds = id")
    ada, bob = summarize(history)
    assert (ada.attempts, ada.done, ada.first_try, ada.errors) == (3, 2, 1, 1)
    assert (ada.median_seconds, ada.tokens, ada.cost, ada.unmeasured) == (2, 2_400, 1.0, 1)
    assert (bob.attempts, bob.done, bob.first_try, bob.success) == (1, 1, 1, 1.0)
    table = as_table([ada, bob])
    assert "| ada | 3 | 2 (67%) | 1 | 1 | 2.0 s | 2,400 | $1.0000 |" in table
    assert table.endswith("1 attempts did not say how many tokens they used.")


def test_report_of_an_agent_that_never_finished(history):
    add(history, "a", Outcome.AGENT_ERROR)
    assert "| ada | 0 | 0 | 0 | 1 | - | unknown | unknown |" in as_table(summarize(history))


def test_history_survives_a_kill(tmp_path):
    """Another connection reads what was written without closing the first one."""
    history = History(tmp_path / "history.db")
    history.start("a", "ada", 1)
    other = sqlite3.connect(tmp_path / "history.db")
    assert other.execute("SELECT count(*) FROM attempts").fetchone() == (1,)
    other.close()
    history.close()
