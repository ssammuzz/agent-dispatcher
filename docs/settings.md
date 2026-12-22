# Settings

`agents.toml` has some general settings and one table for each agent. Paths
start at the folder of the file.

## General

| Setting | Default | |
| --- | --- | --- |
| `timeout_minutes` | 30 | For each attempt: the setup, the agent and the check together |
| `max_attempts` | 3 | Failed attempts before a task is blocked |
| `branch` | `"agents"` | Where the finished work goes. It is created from your current commit |

## Each agent

The name in `[agents.name]` signs its commits.

| Setting | | |
| --- | --- | --- |
| `agent` | one of the two | `"claude"`, `"codex"`, `"opencode"` or `"local"` |
| `command` | one of the two | Any other program, as a list. The task goes to its input, or to `{prompt}` |
| `arguments` | optional | Added to the command of `agent`, for example `["--model", "..."]` |
| `url`, `model` | for `"local"` | A server with the chat API of OpenAI |
| `repository` | required | The top folder of a Git repository |
| `skills` | required | Which tasks it can do |
| `tokens_per_day` | required | Its limit for the last 24 hours |
| `usd_per_day` | optional | It starts nothing else after reaching it. Only works if the agent reports a price |
| `workers` | 1 | Tasks at the same time |
| `check` | optional | Decides if the task is done. Without it, any change is accepted |
| `setup` | optional | Runs before the agent in each copy, for example `["npm", "ci"]` |
| `protected` | optional | Files and folders that it cannot change |
| `show_discarded` | `true`, or `false` for `"local"` | After a failure, the next attempt sees the change that was discarded. [Small models copy it](evaluation.md) |
| `environment` | optional | Extra variables that it needs, such as a key. Only the agent gets them |

In `check`, `{task}` is the id of the task. In the command of the agent, `{attempt}`
is 1 for the first attempt, 2 for the next one and so on. In all of them, `{folder}`
is the folder of `agents.toml`. A check that lives there is out of the reach of an agent
that only changes its copy.

Agents do not get all the variables of your computer. They get the usual ones,
such as `PATH` and `HOME`, and the ones in `environment`. The setup and the check only
get the usual ones, because they run code that an agent could have written.

The copies only have the files that Git knows. If your tests need installed
packages, use `setup`.

## Any other program

It can say what it used by printing this as its last line. Everything is
optional, and `cost` is in dollars:

```json
{"usage": {"input": 1200, "cached": 0, "output": 300, "cost": 0.01}}
```

Otherwise, the tokens that you wrote in the task are the ones that count.

## Where things are saved

Everything is in `.agent-dispatcher/`, next to `agents.toml`. The output of each
attempt is in `logs/`, and `history.db` is a SQLite file that you can open with
any tool.
