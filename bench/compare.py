"""Compares one agent, two variations of it, one with a planner, and a team of three.

All of them use the same model and have the same limit of tokens.

    python bench/compare.py --url http://localhost:11434/v1 --model qwen3.5:4b
    python bench/compare.py --simulated

See README.md in this folder.
"""

import argparse
import json
import os
import platform
import re
import subprocess
import sys
import tomllib
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

from chat_server import ChatServer
from judge import NoSandbox, judge
from report import WAYS, Result, print_tables
from solutions import SOLUTIONS

from agent_dispatcher.config import load_config
from agent_dispatcher.history import History, Outcome
from agent_dispatcher.runner import Runner
from agent_dispatcher.workspace import delete

HERE = Path(__file__).resolve().parent
PROJECT = tomllib.loads((HERE.parent / "pyproject.toml").read_text("utf-8"))["project"]
TASKS = tomllib.loads((HERE / "tasks.toml").read_text("utf-8"))
ARGUMENTS = dict(zip(WAYS, ([], [], ["--self-review"], ["--plan"], ["--team"]), strict=True))
# Enough to start another attempt while there are tokens left.
ESTIMATE = 1000


@dataclass(frozen=True, slots=True)
class Settings:
    url: str
    model: str
    # Sent to the server with every question.
    options: dict
    tokens: int
    minutes: int
    simulated: bool


def run_task(folder: Path, settings: Settings, way: str, repeat: int, name: str) -> Result:
    """Give one task to one agent in a new repository, through the dispatcher."""
    repository = folder / "repository"
    repository.mkdir(parents=True)
    (repository / "README.md").write_text("Write the file that the task asks for.\n", "utf-8")
    identity = ("-c", "user.name=Bench", "-c", "user.email=bench@agent-dispatcher.invalid")
    git(repository, "init", "--quiet")
    git(repository, "add", "--all")
    git(repository, *identity, "-c", "commit.gpgSign=false", "commit", "--quiet", "-m", "Start")

    note, config = folder / "tasks.md", folder / "agents.toml"
    note.write_text(note_for(name), "utf-8")
    config.write_text(config_for(settings, way, repeat), "utf-8")
    Runner(note, load_config(config), lambda message: None).run()

    state = folder / ".agent-dispatcher"
    history = History(state / "history.db")
    attempts = history.query("SELECT * FROM attempts ORDER BY id")
    history.close()
    if attempts[-1]["outcome"] == Outcome.AGENT_ERROR:
        [*_, logs] = sorted((state / "logs").iterdir())
        raise SystemExit((logs / "agent.errors.log").read_text("utf-8").strip())
    passed = attempts[-1]["outcome"] == Outcome.DONE
    # The local agent also says how many questions it asked, and how long the model took.
    used = [last_line(logs / "agent.log") for logs in (state / "logs").iterdir()]
    return Result(
        way=way,
        repeat=repeat,
        task=name,
        passed=passed,
        solved=passed and is_solved(folder, repository, name, settings.simulated),
        attempts=len(attempts),
        unmeasured=sum(row["output"] is None for row in attempts),
        input=sum(row["input"] or 0 for row in attempts),
        output=sum(row["output"] or 0 for row in attempts),
        calls=sum(line.get("calls", 0) for line in used),
        model_seconds=round(sum(line.get("seconds", 0) for line in used), 1),
        seconds=round(sum(row["seconds"] for row in attempts), 1),
    )


def note_for(name: str) -> str:
    task = TASKS[name]
    examples = [f"{call} == {expected}" for call, expected in task["visible"]]
    details = [*task["text"].strip().splitlines(), "Examples:", *examples]
    lines = [f"- [ ] {name} | {task['title']} | code | p1 | {ESTIMATE}"]
    return "\n".join([*lines, *(f"    {line}" for line in details)]) + "\n"


def config_for(settings: Settings, way: str, repeat: int) -> str:
    # Fixed seeds make a run repeatable. Each attempt needs its own, because with the same one a
    # model repeats the same mistake until the tokens end.
    options = json.dumps(settings.options | {"seed": "SEED"})
    options = options.replace('"SEED"', f"{repeat}0{{attempt}}")
    trusted = ["trusted"] if settings.simulated else []
    values = {
        "agent": "local",
        "url": settings.url,
        "model": settings.model,
        "arguments": ["--options", options, *ARGUMENTS[way]],
        "repository": "repository",
        "skills": ["code"],
        "tokens_per_day": settings.tokens,
        "show_discarded": way != "clean retries",
        "check": [sys.executable, str(HERE / "judge.py"), "{task}", "visible", *trusted],
    }
    if "LOCAL_MODEL_KEY" in os.environ:
        values["environment"] = ["LOCAL_MODEL_KEY"]
    # The tokens are the limit, not the attempts.
    general = f"max_attempts = 100\ntimeout_minutes = {settings.minutes}\n[agents.agent]\n"
    # These JSON values are also valid in TOML.
    return general + "".join(f"{key} = {json.dumps(value)}\n" for key, value in values.items())


def is_solved(folder: Path, repository: Path, task: str, trusted: bool) -> bool:
    """Try the hidden cases on the finished work. The agent never sees their result."""
    file = folder / f"{task}.py"
    file.write_text(git(repository, "show", f"agents:{task}.py"), "utf-8")
    right, text = judge(file, "hidden", trusted)
    (folder / "hidden.log").write_text(text, "utf-8")
    return right


def last_line(file: Path) -> dict:
    lines = file.read_text("utf-8", "replace").splitlines() if file.is_file() else []
    try:
        line = json.loads(lines[-1])
    except (IndexError, ValueError):
        return {}
    return line if isinstance(line, dict) else {}


def git(folder: Path, *arguments: str) -> str:
    command = ["git", *arguments]
    return subprocess.run(
        command, cwd=folder, check=True, capture_output=True, encoding="utf-8"
    ).stdout


def computer() -> str:
    """Where the comparison runs. The model can be somewhere else."""
    name = platform.processor() or platform.machine()
    if (file := Path("/proc/cpuinfo")).is_file():
        names = re.findall(r"model name\s*: (.+)", file.read_text())
        name = names[0] if names else name
    return (
        f"{name}, {os.cpu_count()} cores, {platform.system()}, Python {platform.python_version()}"
    )


def fixed_answer(role: str, message: str) -> str:
    """Stands in for a model. The first try is always wrong, and the second one is right."""
    task = message.split("TASK:\n")[-1]
    [name] = re.findall(r"Write (\w+)\.py", task)[:1]
    if role.startswith("You plan"):
        return f"1. Write {name}.py"
    is_right = SOLUTIONS[name] in message
    if role.startswith("You review"):
        return "APPROVED" if is_right else "The examples fail."
    if is_right and "Read the task again" in task:
        return "APPROVED"
    again = (
        "Read the task again" in task
        or "A previous attempt was discarded" in task
        or "A reviewer found" in task
    )
    code = SOLUTIONS[name] if again else "# Not ready\n"
    return f"FILE: {name}.py\n```python\n{code}```"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", help="a server with the chat API of OpenAI")
    parser.add_argument("--model")
    parser.add_argument("--options", type=json.loads, default={}, metavar="JSON")
    parser.add_argument("--server", default="", help="its hardware and versions, for the report")
    parser.add_argument("--simulated", action="store_true", help="fixed answers, without a model")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--first", type=int, default=1, help="repeat to start with")
    parser.add_argument("--tokens", type=int, default=20_000, help="limit for each task")
    parser.add_argument("--minutes", type=int, default=30, help="limit for each attempt")
    parser.add_argument("--tasks", nargs="+", choices=TASKS, default=list(TASKS), metavar="task")
    parser.add_argument("--ways", nargs="+", choices=WAYS, default=list(WAYS), metavar="way")
    parser.add_argument("--folder", type=Path, default=Path("bench-results"))
    options = parser.parse_args()
    if options.simulated == bool(options.url and options.model):
        parser.error("use --url and --model, or --simulated")

    def settings(url: str, model: str) -> Settings:
        limits = (options.tokens, options.minutes, options.simulated)
        return Settings(url, model, options.options, *limits)

    if options.simulated:
        with ChatServer(fixed_answer) as server:
            compare(options, settings(server.url, "none"))
    else:
        compare(options, settings(options.url, options.model))


def compare(options: argparse.Namespace, settings: Settings) -> None:
    """Run what is missing. Each result is saved, so it can be stopped and continued."""
    options.folder.mkdir(parents=True, exist_ok=True)
    if not settings.simulated:
        test_sandbox(options.folder)
    # The address of the server is not saved, because the results are shared.
    about = {
        "model": settings.model,
        "answers": "simulated" if settings.simulated else "real",
        "server": options.server,
        "options": settings.options,
        "tokens": settings.tokens,
        "minutes": settings.minutes,
        "version": PROJECT["version"],
        "computer": computer(),
    }
    file = options.folder / "results.jsonl"
    results = {}
    if file.exists():
        first, *lines = file.read_text("utf-8").splitlines()
        if json.loads(first) | {"date": None} != about | {"date": None}:
            raise SystemExit(f"{file} has results with other settings: use another --folder")
        for result in (Result(**json.loads(line)) for line in lines):
            results[result.way, result.repeat, result.task] = result
    else:
        file.write_text(json.dumps(about | {"date": str(date.today())}) + "\n", "utf-8")

    for repeat in range(options.first, options.repeats + 1):
        for task in options.tasks:
            for way in options.ways:
                if (way, repeat, task) in results:
                    continue
                folder = options.folder.resolve() / f"{repeat}-{task}-{way.replace(' ', '-')}"
                if folder.exists():  # It was left halfway.
                    delete(folder)
                result = run_task(folder, settings, way, repeat, task)
                results[way, repeat, task] = result
                with file.open("a", encoding="utf-8") as output:
                    output.write(json.dumps(asdict(result)) + "\n")
                state = "solved" if result.solved else "not solved"
                used = f"{result.tokens} tokens, {result.seconds:.0f} s"
                print(f"{repeat} {task}, {way}: {state}, {result.attempts} attempts, {used}")
                sys.stdout.flush()
    print_tables([file])


def test_sandbox(folder: Path) -> None:
    """Try it with a right answer, so a broken sandbox does not look like a bad model."""
    file = folder / "split.py"
    file.write_text(SOLUTIONS["split"], "utf-8")
    try:
        right, text = judge(file, "hidden")
    except NoSandbox as error:
        raise SystemExit(str(error)) from None
    if not right:
        raise SystemExit(f"the sandbox does not work here: {text}")


if __name__ == "__main__":
    main()
