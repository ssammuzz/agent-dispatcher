import http.client
import json
import os
import sys
import threading

import pytest

from agent_dispatcher.adapters import CUSTOM, Usage
from agent_dispatcher.config import AgentConfig, Config
from agent_dispatcher.dashboard import Dashboard
from agent_dispatcher.history import Lock, Outcome

NOTE = """\
- [x] a | <b>Bold</b> | python | p1 | 10
- [/] b | B | python | p1 | 10
- [ ] c | C | python | p1 | 10 | after: b
"""


@pytest.fixture
def dashboard(repository, tmp_path):
    note = tmp_path / "tasks.md"
    note.write_text(NOTE, "utf-8")
    agent = AgentConfig(
        "ada",
        CUSTOM,
        (sys.executable,),
        repository,
        frozenset({"python"}),
        100,
        None,
        1,
        os.environ,
    )
    with Dashboard(note, Config((agent,), 1, 3, "agents", tmp_path / "state"), 0) as dashboard:
        threading.Thread(target=dashboard.serve_forever, daemon=True).start()
        yield dashboard
        dashboard.shutdown()


def get(dashboard, path, method="GET", host=None):
    connection = http.client.HTTPConnection("127.0.0.1", dashboard.server_port, timeout=5)
    host = host or f"127.0.0.1:{dashboard.server_port}"
    connection.request(method, path, headers={"Host": host})
    response = connection.getresponse()
    return response, response.read().decode()


def test_state_joins_the_note_and_the_history(dashboard):
    done = dashboard.history.start("a", "ada", 10)
    dashboard.history.finish(done, Outcome.DONE, usage=Usage(input=40, output=2))
    dashboard.history.start("b", "ada", 10)
    response, body = get(dashboard, "/state")
    state = json.loads(body)
    assert [(task["id"], task["status"]) for task in state["tasks"]] == [
        ("a", "done"),
        ("b", "running"),
        ("c", "ready"),
    ]
    [agent] = state["agents"]
    assert (agent["running"], agent["spent"], agent["report"]["done"]) == (["b"], 42, 1)
    assert [attempt["task"] for attempt in state["attempts"]] == ["b", "a"]
    assert state["working"] is False


def test_knows_if_a_dispatcher_is_working(dashboard):
    lock = Lock(dashboard.config.state / "lock.db")
    assert dashboard.state()["working"] is True
    lock.free()
    assert dashboard.state()["working"] is False


def test_a_mistake_in_the_note_is_shown(dashboard):
    dashboard.note.write_text("- [ ] a | b\n", "utf-8")
    state = json.loads(get(dashboard, "/state")[1])
    assert state["tasks"] == []
    assert state["problem"].startswith("line 1")


def test_logs_of_an_attempt(dashboard):
    folder = dashboard.config.state / "logs" / "00007-a"
    folder.mkdir(parents=True)
    (folder / "agent.log").write_text("<script>hello</script>", "utf-8")
    (folder / "check.log").write_text("bad", "utf-8")
    (folder / "change.diff").write_text("+x", "utf-8")
    response, body = get(dashboard, "/logs/7")
    assert (
        body == "=== agent ===\n<script>hello</script>\n\n=== check ===\nbad\n\n=== change ===\n+x"
    )
    assert response.getheader("Content-Type") == "text/plain; charset=utf-8"
    assert response.getheader("X-Content-Type-Options") == "nosniff"


@pytest.mark.parametrize("path", ["/logs/8", "/logs/..%2f..%2fhistory.db", "/logs/", "/other"])
def test_other_addresses_do_not_exist(dashboard, path):
    assert get(dashboard, path)[0].status == 404


def test_page_only_runs_its_own_code(dashboard):
    response, body = get(dashboard, "/")
    policy = response.getheader("Content-Security-Policy")
    nonce = policy.split("'nonce-")[1].split("'")[0]
    assert body.count(f'nonce="{nonce}"') == 2
    assert "NONCE" not in body
    assert "unsafe" not in policy
    assert get(dashboard, "/")[0].getheader("Content-Security-Policy") != policy


def test_another_website_cannot_read_it(dashboard):
    response, body = get(dashboard, "/state", host="evil.example")
    assert response.status == 403
    assert "tasks" not in body
    assert get(dashboard, "/state", host=f"localhost:{dashboard.server_port}")[0].status == 200


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE"])
def test_nothing_can_be_changed(dashboard, method):
    assert get(dashboard, "/state", method)[0].status == 501


def test_only_this_computer_can_connect(dashboard):
    assert dashboard.server_address[0] == "127.0.0.1"
