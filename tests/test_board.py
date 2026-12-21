import pytest

from agent_dispatcher.board import Agent, Board
from agent_dispatcher.notes import Status, Task


def task(id, priority=1, skill="python", tokens=100, after=(), status=Status.READY):
    return Task(id, id, skill, priority, tokens, tuple(after), status=status)


def board(*tasks, budget=1_000, agents=("ada",), max_attempts=3):
    result = Board([Agent(name, frozenset({"python"}), budget) for name in agents], max_attempts)
    result.sync(tasks)
    return result


def test_most_urgent_task_goes_first_and_the_note_breaks_ties():
    work = board(task("later", 3), task("first", 1), task("second", 1))
    order = []
    while claimed := work.claim("ada"):
        order.append(claimed.id)
        work.finish("ada", succeeded=True)
    assert order == ["first", "second", "later"]


def test_agent_has_one_task_at_a_time():
    work = board(task("a"), task("b"))
    work.claim("ada")
    assert work.claim("ada") is None


def test_two_agents_never_get_the_same_task():
    work = board(task("a"), task("b"), agents=("ada", "bob"))
    assert {work.claim("ada").id, work.claim("bob").id} == {"a", "b"}


def test_task_that_needs_another_skill_is_not_given():
    work = board(task("essay", skill="writing"))
    assert work.claim("ada") is None
    assert "skill 'writing'" in work.why_not(work.tasks["essay"])


def test_budget_counts_failed_attempts():
    work = board(task("a", tokens=400), budget=1_000)
    for _ in range(2):
        assert work.claim("ada")
        work.finish("ada", succeeded=False)
    assert work.claim("ada") is None
    assert "budget" in work.why_not(work.tasks["a"])


def test_expensive_task_does_not_stop_a_cheaper_one():
    work = board(task("huge", 1, tokens=5_000), task("small", 2))
    assert work.claim("ada").id == "small"


def test_task_waits_until_everything_before_it_is_done():
    work = board(task("api", 0, after=["spec"]), task("spec", 9), agents=("ada", "bob"))
    assert work.claim("ada").id == "spec"
    assert work.claim("bob") is None
    assert work.why_not(work.tasks["api"]) == "waits for spec"
    work.finish("ada", succeeded=True)
    assert work.claim("bob").id == "api"


def test_task_is_blocked_after_the_last_attempt():
    work = board(task("a"), task("b", after=["a"]), max_attempts=2)
    statuses = []
    for _ in range(2):
        work.claim("ada")
        statuses.append(work.finish("ada", succeeded=False).status)
    assert statuses == [Status.READY, Status.BLOCKED]
    assert work.claim("ada") is None


def test_unblocking_in_the_note_gives_all_the_attempts_again():
    work = board(task("a"), max_attempts=1)
    work.claim("ada")
    work.finish("ada", succeeded=False)
    work.sync([task("a", status=Status.BLOCKED)])
    assert work.claim("ada") is None
    work.sync([task("a")])
    assert work.claim("ada").id == "a"
    assert work.attempts["a"] == 0


def test_note_cannot_change_a_running_task():
    work = board(task("a"), agents=("ada", "bob"))
    running = work.claim("ada")
    work.sync([task("a", priority=9)])
    assert work.claim("bob") is None
    work.sync([])
    assert work.finish("ada", succeeded=True) is running


def test_cancelled_attempt_is_not_counted():
    work = board(task("a"), max_attempts=1)
    work.claim("ada")
    assert work.cancel("ada").status == Status.READY
    assert (work.agents["ada"].spent, work.attempts) == (0, {})


def test_agent_without_a_task_cannot_finish():
    with pytest.raises(ValueError, match="ada has no task"):
        board().finish("ada", succeeded=True)
