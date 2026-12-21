"""Reads tasks from a Markdown note and writes their status back.

A task is one line, and the indented lines below it are its details:

    - [ ] build-api | Build the API | python | p1 | 4000 | after: read-spec
        Use FastAPI. The spec is in docs/spec.md.
"""

import os
import re
import shutil
import time
from dataclasses import dataclass
from enum import StrEnum
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

LINE = re.compile(r"- \[(?P<mark>.)\] (?P<fields>.+)")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


class Status(StrEnum):
    """The character inside the box of each task."""

    READY = " "
    RUNNING = "/"
    DONE = "x"
    BLOCKED = "!"


@dataclass(slots=True)
class Task:
    id: str
    title: str
    skill: str
    priority: int
    tokens: int
    after: tuple[str, ...] = ()
    details: str = ""
    status: Status = Status.READY


class NoteError(Exception):
    """The note has a mistake that only a person can fix."""


def parse_note(text: str) -> list[Task]:
    """Return the tasks in the order of the note. Other lines are ignored."""
    tasks: dict[str, Task] = {}
    lines = text.splitlines()
    for number, line in enumerate(lines, start=1):
        match = LINE.fullmatch(line.rstrip())
        if not match or not _looks_like_a_task(match["fields"]):
            continue
        try:
            task = _parse_fields(match["fields"], match["mark"])
        except ValueError as error:
            raise NoteError(f"line {number}: {error}") from None
        if task.id in tasks:
            raise NoteError(f"line {number}: the id {task.id} is repeated")
        task.details = _details(lines[number:])
        tasks[task.id] = task
    _check_dependencies(tasks)
    return list(tasks.values())


def write_status(path: Path, task_id: str, status: Status) -> bool:
    """Change the box of one task and nothing else. False if the task is gone."""
    lines = path.read_bytes().decode("utf-8").splitlines(keepends=True)
    for index, line in enumerate(lines):
        match = LINE.fullmatch(line.rstrip())
        if match and match["fields"].split("|")[0].strip() == task_id:
            start = match.start("mark")
            lines[index] = line[:start] + status + line[start + 1 :]
            _replace(path, "".join(lines).encode("utf-8"))
            return True
    return False


def _looks_like_a_task(fields: str) -> bool:
    """Tell a task with a mistake from a normal list item, which can also have a '|'."""
    first, *others = fields.split("|")
    return len(others) >= 4 or bool(others and ID.fullmatch(first.strip()))


def _parse_fields(fields: str, mark: str) -> Task:
    parts = [part.strip() for part in fields.split("|")]
    if len(parts) not in (5, 6):
        raise ValueError("expected: id | title | skill | p1 | tokens | after: other-id")
    task_id, title, skill, priority, tokens, *after = parts
    if not ID.fullmatch(task_id):
        raise ValueError(f"{task_id!r} is not a valid id: use letters, numbers, '.', '_' and '-'")
    if not re.fullmatch(r"p[0-9]", priority):
        raise ValueError(f"the priority must go from p0 to p9, not {priority!r}")
    if not re.fullmatch(r"[0-9]{1,12}", tokens):
        raise ValueError(f"the tokens must be a whole number, not {tokens!r}")
    if after and not after[0].startswith("after:"):
        raise ValueError(f"expected 'after: other-id', not {after[0]!r}")
    names = after[0].removeprefix("after:").split(",") if after else []
    return Task(
        id=task_id,
        title=title,
        skill=skill,
        priority=int(priority[1:]),
        tokens=int(tokens),
        after=tuple(name.strip() for name in names),
        status=_status(mark),
    )


def _status(mark: str) -> Status:
    if mark in "xX":
        return Status.DONE
    if mark == Status.BLOCKED:
        return Status.BLOCKED
    # A task left as running belongs to a run that was interrupted.
    return Status.READY


def _details(following: list[str]) -> str:
    details = []
    for line in following:
        if line.strip() and not line.startswith((" ", "\t")):
            break
        details.append(line.strip())
    return "\n".join(details).strip()


def _check_dependencies(tasks: dict[str, Task]) -> None:
    for task in tasks.values():
        for name in task.after:
            if name not in tasks:
                raise NoteError(f"{task.id} waits for {name or 'nothing'!r}, which does not exist")
    try:
        TopologicalSorter({task.id: task.after for task in tasks.values()}).prepare()
    except CycleError as error:
        cycle = " -> ".join(reversed(error.args[1]))
        raise NoteError(f"these tasks wait for each other: {cycle}") from None


def _replace(path: Path, content: bytes) -> None:
    """Write a new file and swap it in, so nobody reads a half-written note."""
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_bytes(content)
    shutil.copymode(path, temporary)
    for attempt in range(20):
        try:
            return os.replace(temporary, path)
        except PermissionError:
            # On Windows, another program can hold the note for a moment.
            if attempt == 19:
                raise
            time.sleep(0.05)
