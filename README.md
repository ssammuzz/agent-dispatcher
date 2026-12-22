# Agent dispatcher

[![Tests](https://github.com/ssammuzz/agent-dispatcher/actions/workflows/tests.yml/badge.svg)](https://github.com/ssammuzz/agent-dispatcher/actions/workflows/tests.yml)

You write tasks in an Obsidian note. This tool hands them to Claude Code, Codex,
OpenCode or a local model, checks what they did, and keeps only the work that
passes. Python, with no dependencies.

An agent saying "done" proves nothing. Here, a task is done when a command that
you choose, such as your tests, ends without errors.

**[See it step by step, with the results of the study](https://samuelmolina.pages.dev/projects/agent-dispatcher/)**

![The dashboard after the demo: three tasks done, one waiting, and a list of attempts](docs/dashboard.png)

## Try it

You need Git and Python 3.12 or newer. The demo uses a script instead of an AI,
so it needs no account and costs nothing.

```bash
pip install git+https://github.com/ssammuzz/agent-dispatcher
agent-dispatcher demo
```

```text
12:00:00 greet: coder started attempt 1
12:00:00 shout: coder started attempt 1
12:00:01 greet: the check failed (exit code 1). It will be tried again
12:00:01 greet: coder started attempt 2
12:00:01 shout: done
12:00:02 greet: done
12:00:02 guide: writer started attempt 1
12:00:03 guide: done

3 of 4 tasks are done
- publish: no agent has the skill 'cloud'
The finished work is in the Git branch agents

Everything is in agent-dispatcher-demo. To see it on a web page:
  cd agent-dispatcher-demo
  agent-dispatcher dashboard
```

The script said that it had finished `greet`, and it was wrong. The check found
the mistake, the second attempt was told what had failed, and it fixed it.

## Use it with real agents

In a Git repository, `agent-dispatcher init` creates two files for the agents
that you have installed. The first one is the note:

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

The second one is `agents.toml`:

```toml
timeout_minutes = 30
max_attempts = 3

[agents.claude]
agent = "claude"
repository = "../api"
skills = ["python"]
tokens_per_day = 1_000_000
workers = 2                             # tasks at the same time
check = ["python", "-m", "pytest"]      # decides if the task is done
protected = ["tests"]                   # the agent cannot change these files

[agents.local]
agent = "local"                         # Ollama, llama.cpp, LM Studio...
url = "http://localhost:11434/v1"
model = "qwen3.5:4b"
repository = "../docs"
skills = ["writing"]
tokens_per_day = 1_000_000
```

Then:

| Command | What it does |
| --- | --- |
| `agent-dispatcher run` | Works until nothing else can start. With `--watch`, waits for new tasks |
| `agent-dispatcher dashboard` | Shows the work on a web page that only your computer can open |
| `agent-dispatcher report` | Shows how many attempts of each agent were right, and what they used |

[docs/settings.md](docs/settings.md) explains every setting, and
[docs/adapters.md](docs/adapters.md) how each program is called.

## What it takes care of

- **Your files.** Each attempt works in its own copy of the repository. Good work
  is joined in a separate branch called `agents`, and you decide what to do with
  it. Failed work is thrown away.
- **Several agents at once.** If other work was finished meanwhile, both are
  joined and checked again before they count. Two changes that are right on their
  own can be wrong together.
- **Crashes.** Every attempt is saved in SQLite. After a power cut, the next run
  knows what was finished, and what has to start again.
- **Spending.** Each agent has a limit of tokens, and of dollars if you want, for
  every 24 hours. If the agent says what it really used, that number counts.
- **Agents that do not work.** An expired login is not the fault of the task. The
  task stays ready and the agent rests for a while.

**Before you start:** whoever can edit the note can tell an agent on your
computer what to do, and a check runs code that an agent wrote. The copies
protect your work from mistakes. They are not a sandbox, so be careful with
shared vaults and give each agent only the permissions it needs.

## How it works

```mermaid
flowchart LR
    note[Obsidian note] <--> runner
    runner <--> board[board: who does what]
    runner --> copy[copy of the repository]
    copy --> agent[agent] --> check{check}
    check -- passes --> branch[branch agents]
    check -- fails --> runner
    runner --> history[(history.db)]
    history --> dashboard[dashboard and report]
```

| File | What it does |
| --- | --- |
| `notes.py` | Reads the tasks and changes one character to save a status |
| `board.py` | Decides who does what. It runs nothing and reads no files |
| `workspace.py` | Makes the copies and joins the good work, with Git |
| `processes.py` | Runs a program and can stop it with everything it started |
| `history.py` | Remembers the attempts |
| `adapters.py` | Knows how to call each agent and how to read what it used |
| `local.py` | A small agent for local models |
| `runner.py` | Connects all of them |

[docs/decisions.md](docs/decisions.md) explains the choices behind it.

## What has been tested

| | How | Result |
| --- | --- | --- |
| The dispatcher | Tests on Linux and Windows, with scripts as agents | They run on every change |
| Claude Code, Codex and OpenCode | The real programs, with a server that gives fixed answers instead of a model | They run on every change, on Linux |
| Two real models, Qwen3.5-4B and Swift-Qwen4-35B | 1,200 runs of 12 small Python tasks | [The report](docs/evaluation.md) |

### One agent or a team?

![Share of the runs that each way solved, with each model](docs/evaluation/solved.svg)

With the same limit of tokens, a team of a planner, a coder and a reviewer with a
small model solved 35.8% of the runs. One agent with a larger model solved 78.3%.
With the larger model, the roles did not clearly help, and they used more tokens.

It also changed this tool. The small model copied its own discarded work, with the
same mistake, so now local models do not see it.

Twelve short tasks are not enough to generalize. [The report](docs/evaluation.md)
has the method, the mistakes that were found, the failures and the limits.

```bash
git clone https://github.com/ssammuzz/agent-dispatcher
cd agent-dispatcher
pip install -e ".[dev]"
pytest
```

## Limits

- Checks run one at a time when work is joined, so many agents with slow tests
  wait for each other.
- An agent can use more than its limit in its last task, because it says what it
  used at the end.
- On Windows, programs that an agent leaves running after it ends are not stopped.
- The real programs are only tested on Linux.
- One dispatcher for each `agents.toml`.

## Where it comes from

In a team project I proposed grouping agents into departments and sharing the
tasks in Obsidian, and I used a terminal tool that passed my tasks to an
available assistant. This is a new implementation, with no code or documents
from that project.

Claude wrote the code, the tests and the documentation, and made most of the
technical decisions. The idea of the workflow and the decision about what to
build are mine.

## License

[MIT](LICENSE)
