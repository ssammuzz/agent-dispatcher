"""The agent for local models, against a server with fixed answers. No model is used here."""

import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from chat_server import ChatServer
from conftest import commit

from agent_dispatcher.local import read_files, write_files

FILE = "FILE: {}\n```python\n{}```\n"


def run(repository, url, *arguments, task="Write a.py"):
    command = [sys.executable, "-P", "-m", "agent_dispatcher.local", "--url", url]
    return subprocess.run(
        [*command, "--model", "fixed", *arguments],
        cwd=repository,
        input=task,
        capture_output=True,
        text=True,
    )


def usage(result):
    return json.loads(result.stdout.splitlines()[-1])["usage"]


def test_writes_the_files_that_the_model_answers(repository):
    with ChatServer(lambda role, message: "Sure!\n\n" + FILE.format("src/a.py", "x = 1\n")) as chat:
        result = run(repository, chat.url)
    assert (repository / "src/a.py").read_bytes() == b"x = 1\n"
    assert result.returncode == 0
    [request] = chat.requests
    message = request["messages"][1]["content"]
    assert "FILE: README.md\n```\nStart\n```" in message
    assert message.endswith("TASK:\nWrite a.py")
    assert usage(result)["input"] > 0 and usage(result)["output"] > 0
    last = json.loads(result.stdout.splitlines()[-1])
    assert last["calls"] == 1 and last["seconds"] > 0


def test_options_and_key_go_to_the_server(repository, monkeypatch):
    monkeypatch.setenv("LOCAL_MODEL_KEY", "abc")
    options = {"temperature": 0.7, "chat_template_kwargs": {"enable_thinking": False}}
    with ChatServer(lambda role, message: FILE.format("a.py", "x = 1\n")) as chat:
        run(repository, chat.url, "--options", json.dumps(options))
    [request] = chat.requests
    assert request.items() >= (options | {"model": "fixed", "key": "Bearer abc"}).items()
    assert request["program"].startswith("agent-dispatcher")


def test_the_key_does_not_go_to_another_address(repository, monkeypatch):
    monkeypatch.setenv("LOCAL_MODEL_KEY", "abc")
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{other.server_port}/")
            self.end_headers()

        def do_GET(self):
            received.append(self.headers.get("Authorization"))
            self.send_error(404)

        def log_message(self, *_arguments):
            pass

    with (
        HTTPServer(("127.0.0.1", 0), Handler) as first,
        HTTPServer(("127.0.0.1", 0), Handler) as other,
    ):
        for server in (first, other):
            threading.Thread(target=server.serve_forever, daemon=True).start()
        run(repository, f"http://127.0.0.1:{first.server_port}/v1")
        first.shutdown()
        other.shutdown()
    assert received == [None]


def test_team_plans_writes_and_reviews(repository):
    answers = {
        "You plan": "1. Write a.py",
        "You are a careful": FILE.format("a.py", "x = 1\n"),
        "You review": "x should be 2",
    }

    def answer(role, message):
        if "x should be 2" in message:
            return FILE.format("a.py", "x = 2\n")
        return next(text for start, text in answers.items() if role.startswith(start))

    with ChatServer(answer) as chat:
        result = run(repository, chat.url, "--team")
    assert (repository / "a.py").read_text() == "x = 2\n"
    assert len(chat.requests) == 4
    assert "PLAN:\n1. Write a.py" in chat.requests[1]["messages"][1]["content"]
    assert "x = 1" in chat.requests[2]["messages"][1]["content"]
    assert result.returncode == 0


def test_team_stops_when_the_review_is_good(repository):
    def answer(role, message):
        return "APPROVED" if role.startswith("You review") else FILE.format("a.py", "x = 1\n")

    with ChatServer(answer) as chat:
        run(repository, chat.url, "--team")
    assert len(chat.requests) == 3


def test_a_planner_can_work_without_a_reviewer(repository):
    def answer(role, message):
        return "1. Write a.py" if role.startswith("You plan") else FILE.format("a.py", "x = 1\n")

    with ChatServer(answer) as chat:
        run(repository, chat.url, "--plan")
    assert len(chat.requests) == 2
    assert "PLAN:\n1. Write a.py" in chat.requests[1]["messages"][1]["content"]


def test_an_agent_can_review_its_own_work(repository):
    """It keeps the same role, and stops when it finds nothing else."""

    def answer(role, message):
        if "x = 2" in message:
            return "APPROVED"
        number = 2 if "sentence by sentence" in message else 1
        return FILE.format("a.py", f"x = {number}\n")

    with ChatServer(answer) as chat:
        run(repository, chat.url, "--self-review")
    assert (repository / "a.py").read_text() == "x = 2\n"
    assert len(chat.requests) == 3
    assert len({request["messages"][0]["content"] for request in chat.requests}) == 1


def test_an_agent_that_always_finds_something_stops(repository):
    with ChatServer(lambda role, message: FILE.format("a.py", "x = 1\n")) as chat:
        run(repository, chat.url, "--self-review")
    assert len(chat.requests) == 3


def test_answer_without_files_is_a_failed_task_and_not_a_broken_agent(repository):
    with ChatServer(lambda role, message: "I cannot do that") as chat:
        result = run(repository, chat.url)
    assert result.returncode == 0
    assert "did not answer with any file" in result.stderr
    assert usage(result)["output"] > 0


def test_server_that_does_not_answer_is_a_broken_agent(repository):
    result = run(repository, "http://127.0.0.1:9/v1")
    assert result.returncode == 1
    assert usage(result) == {"input": 0, "output": 0}


def test_modules_of_the_repository_do_not_replace_the_ones_of_python(repository):
    commit(repository, json__py="raise SystemExit('the wrong module')")
    with ChatServer(lambda role, message: FILE.format("a.py", "x = 1\n")) as chat:
        assert run(repository, chat.url).returncode == 0


@pytest.mark.parametrize(
    "path", ["../out.py", "/tmp/out.py", ".git/config", ".GIT/hooks/pre-commit", "a/../../out.py"]
)
def test_cannot_write_outside_the_repository(repository, monkeypatch, path):
    monkeypatch.chdir(repository)
    with pytest.raises(ValueError, match="outside the repository"):
        write_files(FILE.format(path, "x\n"))


def test_long_and_binary_files_are_not_sent(repository, monkeypatch):
    monkeypatch.chdir(repository)
    commit(repository, long__txt="x" * 50_000)
    (repository / "image.png").write_bytes(b"\xff\xd8")
    text = read_files()
    assert "FILE: long.txt\n(too long to show)" in text
    assert "image.png" not in text
