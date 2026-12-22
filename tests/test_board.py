import pytest

from agent_dispatcher.board import ERRORS_TO_PAUSE, PAUSE_SECONDS, Agent, Board
from agent_dispatcher.history import Outcome
from agent_dispatcher.notes import Status, Task

DONE, FAILED, ERROR = Outcome.DONE, Outcome.FAILED, Outcome.AGENT_ERROR


def task(id, priority=1, skill="python", tokens=100, after=(), status=Status.READY):
    return Task(id, id, skill, priority, tokens, tuple(after), status=status)


def board(*tasks, agents=("ada",), max_attempts=3, **settings):
    settings = {"budget": 1_000} | settings
    result = Board(
        [Agent(name, frozenset({"python"}), **settings) for name in agents], max_attempts
    )
    result.sync(tasks)
    return result


def test_most_urgent_task_goes_first_and_the_note_breaks_ties():
    work = board(task("later", 3), task("first", 1), task("second", 1))
    order = []
    while claimed := work.claim("ada", 0):
        order.append(claimed.id)
        work.finish("ada", claimed.id, DONE, 0)
    assert order == ["first", "second", "later"]


def test_agent_has_as_many_tasks_as_workers():
    work = board(task("a"), task("b"), task("c"), workers=2)
    assert [work.claim("ada", 0).id, work.claim("ada", 0).id] == ["a", "b"]
    assert work.claim("ada", 0) is None
    work.finish("ada", "a", DONE, 0)
    assert work.claim("ada", 0).id == "c"


def test_two_agents_never_get_the_same_task():
    work = board(task("a"), task("b"), agents=("ada", "bob"))
    assert {work.claim("ada", 0).id, work.claim("bob", 0).id} == {"a", "b"}


def test_task_that_needs_another_skill_is_not_given():
    work = board(task("essay", skill="writing"))
    assert work.claim("ada", 0) is None
    assert "skill 'writing'" in work.why_not(work.tasks["essay"], 0)


def test_budget_counts_what_is_running():
    work = board(task("a", tokens=600), task("b", tokens=600), workers=2)
    assert work.claim("ada", 0).id == "a"
    assert work.claim("ada", 0) is None
    work.agents["ada"].spent = 500
    work.finish("ada", "a", DONE, 0)
    assert "budget" in work.why_not(work.tasks["b"], 0)
    work.agents["ada"].spent = 400
    assert work.claim("ada", 0).id == "b"


def test_agent_stops_at_its_limit_of_dollars():
    work = board(task("a"), budget_usd=5)
    work.agents["ada"].spent_usd = 5.01
    assert work.claim("ada", 0) is None
    work.agents["ada"].spent_usd = 4.99
    assert work.claim("ada", 0)


def test_expensive_task_does_not_stop_a_cheaper_one():
    work = board(task("huge", 1, tokens=5_000), task("small", 2))
    assert work.claim("ada", 0).id == "small"


def test_task_waits_until_everything_before_it_is_done():
    work = board(task("api", 0, after=["spec"]), task("spec", 9), agents=("ada", "bob"))
    assert work.claim("ada", 0).id == "spec"
    assert work.claim("bob", 0) is None
    assert work.why_not(work.tasks["api"], 0) == "waits for spec"
    work.finish("ada", "spec", DONE, 0)
    assert work.claim("bob", 0).id == "api"


def test_task_is_blocked_after_the_last_attempt():
    work = board(task("a"), task("b", after=["a"]), max_attempts=2)
    results = []
    for _ in range(2):
        work.claim("ada", 0)
        results.append((work.finish("ada", "a", FAILED, 0), work.tasks["a"].status))
    assert results == [(Outcome.FAILED, Status.READY), (Outcome.BLOCKED, Status.BLOCKED)]
    assert work.claim("ada", 0) is None


def test_unblocking_in_the_note_gives_all_the_attempts_again():
    work = board(task("a"), max_attempts=1)
    work.claim("ada", 0)
    work.finish("ada", "a", FAILED, 0)
    work.sync([task("a", status=Status.BLOCKED)])
    assert work.claim("ada", 0) is None
    work.sync([task("a")])
    assert work.claim("ada", 0).id == "a"
    assert work.failures["a"] == 0


def test_errors_of_the_agent_do_not_count_against_the_task():
    work = board(task("a"), agents=("broken", "good"), max_attempts=1)
    for _ in range(ERRORS_TO_PAUSE):
        assert work.claim("broken", 0)
        assert work.finish("broken", "a", ERROR, 0) == ERROR
    assert work.claim("broken", 0) is None
    assert work.why_not(work.tasks["a"], 0) == "can start"
    assert work.claim("good", 0).id == "a"
    work.finish("good", "a", DONE, 0)


def test_paused_agent_comes_back_later():
    work = board(task("a"))
    for _ in range(ERRORS_TO_PAUSE):
        work.claim("ada", 0)
        work.finish("ada", "a", ERROR, 100)
    assert work.why_not(work.tasks["a"], 100) == "ada is not working"
    assert work.claim("ada", 99 + PAUSE_SECONDS) is None
    assert work.claim("ada", 100 + PAUSE_SECONDS)


@pytest.mark.parametrize("other", [DONE, FAILED])
def test_only_errors_in_a_row_pause_the_agent(other):
    work = board(*(task(str(number)) for number in range(9)))
    for outcome in (ERROR, ERROR, other, ERROR, ERROR):
        claimed = work.claim("ada", 0)
        work.finish("ada", claimed.id, outcome, 0)
    assert work.claim("ada", 0)


def test_note_cannot_change_a_running_task():
    work = board(task("a"), agents=("ada", "bob"))
    running = work.claim("ada", 0)
    work.sync([task("a", priority=9)])
    assert work.claim("bob", 0) is None
    assert work.tasks["a"] is running
    work.sync([])
    assert work.finish("ada", "a", DONE, 0) == DONE


def test_task_marked_in_progress_by_hand_can_start():
    work = board(task("a", status=Status.RUNNING))
    assert work.claim("ada", 0).id == "a"
