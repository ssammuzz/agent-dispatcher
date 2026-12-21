# Agent dispatcher

[![Tests](https://github.com/ssammuzz/agent-dispatcher/actions/workflows/tests.yml/badge.svg)](https://github.com/ssammuzz/agent-dispatcher/actions/workflows/tests.yml)

You write tasks in an Obsidian note. This tool hands them to command-line AI
agents such as Claude Code or Codex, checks what they did, and ticks the ones
that really work. Python, with no dependencies.

An agent saying "done" proves nothing. Here, a task is done when a command that
you choose, such as your tests, ends without errors.

> **Status: v0.1.0.** Tested on Linux and Windows with scripted agents. It has
> not been measured with real AI models yet: that is the next step.

## The note

```markdown
- [ ] greet | Write greet.py | python | p1 | 2000
    A function greet(name) that returns "Hello, " and the name.
- [ ] guide | Write the guide | writing | p1 | 1500 | after: greet
```

Each task has an id, a title, the skill it needs, a priority from `p0` to `p9`,
the tokens you expect it to use and, if needed, the tasks that go first. The
indented lines are its details. Everything else in the note is ignored.

The box shows the status: `[/]` in progress, `[x]` done and `[!]` blocked after
too many attempts. Change `[!]` back to `[ ]` to try again.

## Try it

Requires Python 3.12 or newer. The example uses a script instead of an AI, so it
needs no account.

```bash
git clone https://github.com/ssammuzz/agent-dispatcher.git
cd agent-dispatcher
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e .
cd example
agent-dispatcher tasks.md
```

```text
12:00:00 greet: coder started attempt 1
12:00:00 greet: the check failed: exit code 1. It will be tried again
12:00:01 greet: coder started attempt 2
12:00:01 greet: done
12:00:01 guide: writer started attempt 1
12:00:01 guide: done

2 of 3 tasks are done
- publish: no agent has the skill 'cloud'
```

The first version of `greet.py` was wrong. The script said that it had finished,
the check found the mistake, and the second attempt fixed it.

## Use it with real agents

Describe them in `agents.toml`:

```toml
timeout_minutes = 30
max_attempts = 3

[agents.claude]
command = ["claude", "-p", "--permission-mode", "acceptEdits"]
folder = "../api"
skills = ["python"]
budget = 200_000                        # estimated tokens, for each run
check = ["python", "-m", "pytest"]      # decides if the task is done
cleanup = ["git", "stash", "-u"]        # after a failed attempt

[agents.codex]
command = ["codex", "exec", "--sandbox", "workspace-write", "-"]
folder = "../docs"
skills = ["writing"]
budget = 100_000
```

The task goes to the input of the command, or to `{prompt}` if you write it as
one of the arguments. Add `--watch` to keep waiting for new tasks. The output of
each attempt is saved in `logs/`.

**Before you start:** whoever can edit the note can tell an agent on your
computer what to do. Be careful with shared vaults, give each agent only the
permissions it needs, and do not leave passwords in its folder.

## How it works

| File | What it does |
| --- | --- |
| `notes.py` | Reads the tasks and changes one character to save a status |
| `board.py` | Decides who does what. It runs nothing and reads no files |
| `processes.py` | Runs a program and can stop it with everything it started |
| `runner.py` | Connects the three |
| `config.py`, `cli.py` | The settings and the command line |

[docs/decisions.md](docs/decisions.md) explains the choices behind it.

```bash
pip install -e ".[dev]"
pytest
```

## Limits

- The tokens are your estimates. The tool does not know how many were used.
- Each agent has its own folder and one task at a time.
- Without `cleanup`, the changes of a failed attempt stay in the folder.
- Run one dispatcher for each note.

## Next step

Give the same 30 tasks, with the same budget, to one agent and to a team with an
orchestrator, a coder and a reviewer. Which one passes more checks? The idea of
the team is mine, and I want to know if it is right.

## Where it comes from

In a team project I proposed grouping agents into departments and sharing the
tasks in Obsidian, and I used a terminal tool that passed my tasks to an
available assistant. This is a new implementation, with no code or documents
from that project.

Claude wrote the code, the tests and the documentation. The idea of the workflow
and the decision about what to build are mine.

## License

[MIT](LICENSE)
