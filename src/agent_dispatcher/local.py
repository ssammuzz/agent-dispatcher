"""A small agent for models without one: Ollama, llama.cpp, LM Studio or any compatible server.

It sends the task and the files of the repository to the model, and writes the files that
the model answers. It cannot run commands. The dispatcher runs it as a program:

    python -m agent_dispatcher.local --url http://localhost:11434/v1 --model qwen3.5:4b
"""

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

MAX_FILES_CHARACTERS = 40_000

FORMAT = """\
Answer with every file that you create or change, complete, in this format:

FILE: path/to/file.py
```
the whole content of the file
```"""

CODER = f"You are a careful programmer. Do what the task asks and nothing else.\n\n{FORMAT}"
PLANNER = """\
You plan the work of a programmer. In at most six short steps, say what to change in which file
and which special cases matter. Do not write code."""
REVIEWER = """\
You review a change against the task. Look for wrong results and missing cases. If it is right,
answer only APPROVED. If it is not, list the problems. Do not write code."""

ANSWER = re.compile(r"^FILE: *(?P<path>\S.*?) *\n+```[^\n]*\n(?P<content>.*?)^```", re.M | re.S)


@dataclass(slots=True)
class Model:
    """A chat server with the API of OpenAI, and the tokens used so far."""

    url: str
    name: str
    temperature: float
    usage: dict[str, int] = field(default_factory=lambda: {"input": 0, "output": 0})

    def ask(self, role: str, message: str) -> str:
        body = {
            "model": self.name,
            "temperature": self.temperature,
            "messages": [
                {"role": "system", "content": role},
                {"role": "user", "content": message},
            ],
        }
        headers = {"Content-Type": "application/json"}
        if key := os.environ.get("LOCAL_MODEL_KEY"):
            headers["Authorization"] = f"Bearer {key}"
        request = urllib.request.Request(
            f"{self.url.rstrip('/')}/chat/completions", json.dumps(body).encode(), headers
        )
        with urllib.request.urlopen(request) as response:
            answer = json.load(response)
        self.usage["input"] += answer["usage"]["prompt_tokens"]
        self.usage["output"] += answer["usage"]["completion_tokens"]
        return answer["choices"][0]["message"]["content"] or ""


def read_files() -> str:
    """The text files that Git knows, up to a limit."""
    command = ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    names = subprocess.run(command, capture_output=True, check=True).stdout.decode().split("\0")
    parts, left = [], MAX_FILES_CHARACTERS
    for name in filter(None, names):
        try:
            text = Path(name).read_text("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if len(text) > left:
            parts.append(f"FILE: {name}\n(too long to show)")
            continue
        left -= len(text)
        parts.append(f"FILE: {name}\n```\n{text}```")
    return "\n\n".join(parts) or "The repository is empty."


def write_files(answer: str) -> list[str]:
    """Write the files of the answer and return their names."""
    written = []
    for match in ANSWER.finditer(answer):
        path = PurePosixPath(match["path"].strip("`*"))
        target = Path(path)
        inside = target.resolve().is_relative_to(Path.cwd().resolve())
        if path.is_absolute() or not inside or ".git" in str(path).lower().split("/"):
            raise ValueError(f"the model tried to write outside the repository: {path}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(match["content"], "utf-8", newline="\n")
        written.append(str(path))
    return written


def work_alone(model: Model, task: str) -> None:
    answer = model.ask(CODER, f"{read_files()}\n\nTASK:\n{task}")
    print(answer)
    if not write_files(answer):
        raise ValueError("the model did not answer with any file")


def work_as_team(model: Model, task: str) -> None:
    """A planner, a coder and a reviewer. The coder gets one chance to fix the review."""
    plan = model.ask(PLANNER, f"{read_files()}\n\nTASK:\n{task}")
    print(f"PLAN\n{plan}\n")
    work_alone(model, f"{task}\n\nPLAN:\n{plan}")
    review = model.ask(REVIEWER, f"{read_files()}\n\nTASK:\n{task}")
    print(f"REVIEW\n{review}\n")
    if "APPROVED" not in review:
        work_alone(model, f"{task}\n\nA reviewer found these problems in the files:\n{review}")


def main() -> int:
    parser = argparse.ArgumentParser(prog="agent_dispatcher.local", description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--temperature", type=float, default=0.2)
    parser.add_argument("--team", action="store_true", help="planner, coder and reviewer")
    options = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    task = sys.stdin.buffer.read().decode("utf-8")
    model = Model(options.url, options.model, options.temperature)
    try:
        (work_as_team if options.team else work_alone)(model, task)
    except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError) as error:
        print(f"Error: {error}", file=sys.stderr)
        # A model that answers badly failed the task. A server that does not answer did not try.
        return 0 if model.usage["output"] else 1
    finally:
        print(json.dumps({"usage": model.usage}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
