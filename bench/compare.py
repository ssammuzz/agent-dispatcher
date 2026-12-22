"""Compares one agent with a team of three, with the same model and the same tokens.

    python bench/compare.py --url http://localhost:11434/v1 --model qwen3.5:4b
    python bench/compare.py --simulated

See README.md in this folder.
"""

import argparse
import json
import re
import statistics
import subprocess
import sys
import tomllib
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from chat_server import ChatServer
from solutions import SOLUTIONS

from agent_dispatcher.config import load_config
from agent_dispatcher.history import History, Outcome
from agent_dispatcher.runner import Runner

HERE = Path(__file__).resolve().parent
CASES = HERE / "cases.py"
WAYS = {"one agent": [], "team": ["--team"]}
# Enough to start another attempt while there are tokens left.
ESTIMATE = 1000


@dataclass(frozen=True, slots=True)
class Result:
    way: str
    repeat: int
    task: str
    # Passed the examples that the agent could see.
    passed: bool
    # Passed also the hidden cases, which is what counts.
    solved: bool
    attempts: int
    tokens: int
    seconds: float


@dataclass(frozen=True, slots=True)
class Settings:
    url: str
    model: str
    tokens: int
    minutes: int


def run_task(folder: Path, settings: Settings, way: str, repeat: int, name: str) -> Result:
    """Give one task to one agent in a new repository, through the dispatcher."""
    task = tomllib.loads((HERE / "tasks.toml").read_text("utf-8"))[name]
    repository = folder / "repository"
    repository.mkdir(parents=True)
    (repository / "README.md").write_text("Write the file that the task asks for.\n", "utf-8")
    identity = ("-c", "user.name=Bench", "-c", "user.email=bench@agent-dispatcher.invalid")
    git(repository, "init", "--quiet")
    git(repository, "add", "--all")
    git(repository, *identity, "-c", "commit.gpgSign=false", "commit", "--quiet", "-m", "Start")

    examples = [f"{call} == {expected}" for call, expected in task["visible"]]
    details = [*task["text"].strip().splitlines(), "Examples:", *examples]
    note = folder / "tasks.md"
    lines = [f"- [ ] {name} | {task['title']} | code | p1 | {ESTIMATE}"]
    note.write_text("\n".join([*lines, *(f"    {line}" for line in details)]) + "\n", "utf-8")
    config = folder / "agents.toml"
    values = {
        "agent": "local",
        "url": settings.url,
        "model": settings.model,
        "repository": "repository",
        "skills": ["code"],
        "tokens_per_day": settings.tokens,
        "check": [sys.executable, str(CASES), "{task}", "visible"],
    } | ({"arguments": WAYS[way]} if WAYS[way] else {})
    # The tokens are the limit, not the attempts.
    general = f"max_attempts = 100\ntimeout_minutes = {settings.minutes}\n[agents.agent]\n"
    # These JSON values are also valid in TOML.
    agent = "".join(f"{key} = {json.dumps(value)}\n" for key, value in values.items())
    config.write_text(general + agent, "utf-8")

    Runner(note, load_config(config), lambda message: None).run()

    history = History(folder / ".agent-dispatcher" / "history.db")
    attempts = history.query("SELECT * FROM attempts ORDER BY id")
    history.close()
    if attempts[-1]["outcome"] == Outcome.AGENT_ERROR:
        [*_, logs] = sorted((folder / ".agent-dispatcher" / "logs").iterdir())
        raise SystemExit((logs / "agent.errors.log").read_text("utf-8").strip())
    passed = attempts[-1]["outcome"] == Outcome.DONE
    return Result(
        way=way,
        repeat=repeat,
        task=name,
        passed=passed,
        solved=passed and is_right(folder / "final", repository, name),
        attempts=len(attempts),
        tokens=sum((row["input"] or 0) + (row["output"] or 0) for row in attempts),
        seconds=round(sum(row["seconds"] for row in attempts), 1),
    )


def is_right(folder: Path, repository: Path, task: str) -> bool:
    """Try the hidden cases on the finished work. The agent never sees their result."""
    folder.mkdir()
    (folder / f"{task}.py").write_text(git(repository, "show", f"agents:{task}.py"), "utf-8")
    command = [sys.executable, str(CASES), task, "hidden"]
    try:
        with (folder / "hidden.log").open("wb") as output:
            return not subprocess.run(command, cwd=folder, stdout=output, timeout=30).returncode
    except subprocess.TimeoutExpired:
        return False


def git(folder: Path, *arguments: str) -> str:
    command = ["git", *arguments]
    return subprocess.run(
        command, cwd=folder, check=True, capture_output=True, encoding="utf-8"
    ).stdout


def table(results: Iterable[Result]) -> str:
    results = list(results)
    lines = [
        "| | Solved | Only the examples | Tokens for each solved task | Median time |",
        "| --- | --- | --- | --- | --- |",
    ]
    for way in WAYS:
        mine = [result for result in results if result.way == way]
        if not mine:
            continue
        solved = sum(result.solved for result in mine)
        partly = sum(result.passed and not result.solved for result in mine)
        tokens = sum(result.tokens for result in mine)
        price = f"{tokens / solved:,.0f}" if solved else "-"
        seconds = statistics.median(result.seconds for result in mine)
        share = f"{solved} of {len(mine)} ({solved / len(mine):.0%})"
        lines.append(f"| {way} | {share} | {partly} | {price} | {seconds:.0f} s |")

    lines += ["", f"| Task | {' | '.join(WAYS)} |", "| --- | --- | --- |"]
    better = dict.fromkeys(WAYS, 0)
    for task in dict.fromkeys(result.task for result in results):
        scores = {}
        for way in WAYS:
            mine = [result.solved for result in results if (result.way, result.task) == (way, task)]
            scores[way] = (sum(mine), len(mine))
        lines.append(f"| {task} | " + " | ".join(f"{a} of {b}" for a, b in scores.values()) + " |")
        one, team = (solved / max(total, 1) for solved, total in scores.values())
        if one != team:
            better["one agent" if one > team else "team"] += 1
    lines.append(
        f"\nOne agent was better in {better['one agent']} tasks and the team in {better['team']}."
    )
    return "\n".join(lines)


def fixed_answer(role: str, message: str) -> str:
    """Stands in for a model. The first try is always wrong, and the second one is right."""
    task = message.split("TASK:\n")[-1]
    [name] = re.findall(r"Write (\w+)\.py", task)[:1]
    if role.startswith("You plan"):
        return f"1. Write {name}.py"
    if role.startswith("You review"):
        return "APPROVED" if SOLUTIONS[name] in message else "The examples fail."
    again = "A previous attempt was discarded" in task or "A reviewer found" in task
    code = SOLUTIONS[name] if again else "# Not ready\n"
    return f"FILE: {name}.py\n```python\n{code}```"


def main() -> None:
    names = list(tomllib.loads((HERE / "tasks.toml").read_text("utf-8")))
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", help="a server with the chat API of OpenAI")
    parser.add_argument("--model")
    parser.add_argument("--simulated", action="store_true", help="fixed answers, without a model")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--tokens", type=int, default=40_000, help="limit for each task")
    parser.add_argument("--minutes", type=int, default=15, help="limit for each attempt")
    parser.add_argument("--tasks", nargs="+", choices=names, default=names, metavar="task")
    parser.add_argument("--folder", type=Path, default=Path("bench-results"))
    options = parser.parse_args()
    if options.simulated == bool(options.url and options.model):
        parser.error("use --url and --model, or --simulated")
    if options.simulated:
        with ChatServer(fixed_answer) as server:
            compare(options, Settings(server.url, "none", options.tokens, options.minutes))
    else:
        compare(options, Settings(options.url, options.model, options.tokens, options.minutes))


def compare(options: argparse.Namespace, settings: Settings) -> None:
    """Run what is missing. Each result is saved, so it can be stopped and continued."""
    options.folder.mkdir(parents=True, exist_ok=True)
    kind = "simulated" if options.simulated else "real"
    about = {"model": settings.model, "tokens": settings.tokens, "answers": kind}
    file = options.folder / "results.jsonl"
    results = {}
    if file.exists():
        first, *lines = file.read_text("utf-8").splitlines()
        if json.loads(first) != about:
            raise SystemExit(f"{file} has results with other settings: use another --folder")
        for result in (Result(**json.loads(line)) for line in lines):
            results[result.way, result.repeat, result.task] = result
    else:
        file.write_text(json.dumps(about) + "\n", "utf-8")

    for repeat in range(1, options.repeats + 1):
        for task in options.tasks:
            for way in WAYS:
                if (way, repeat, task) in results:
                    continue
                folder = options.folder.resolve() / f"{repeat}-{task}-{way.replace(' ', '-')}"
                if folder.exists():
                    raise SystemExit(f"{folder} was left halfway: delete it to continue")
                result = run_task(folder, settings, way, repeat, task)
                results[way, repeat, task] = result
                with file.open("a", encoding="utf-8") as output:
                    output.write(json.dumps(asdict(result)) + "\n")
                state = "solved" if result.solved else "not solved"
                print(f"{repeat} {task}, {way}: {state}, {result.tokens} tokens", flush=True)

    if options.simulated:
        print("\nSIMULATED: there is no model, so these numbers say nothing about AI.")
    print(f"\n{table(results.values())}")


if __name__ == "__main__":
    main()
