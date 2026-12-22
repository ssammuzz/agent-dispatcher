# How each agent is called

| `agent` | Command | Tested version |
| --- | --- | --- |
| `claude` | `claude -p --output-format json --permission-mode acceptEdits` | 2.1.354 |
| `codex` | `codex exec --json --sandbox workspace-write` | 0.179.0 |
| `opencode` | `opencode run --format json` | 1.19.6 |

All of them read the task from their input and work in the current folder.

## What they report

| | Tokens | Price |
| --- | --- | --- |
| Claude Code | Yes. The new, cached and stored ones are added | Yes |
| Codex | Yes | No |
| OpenCode | Yes. The ones used for reasoning count as output | Yes, if it knows the model |
| `local` | Yes, the ones that the server says | No |

The price of Claude Code is what the API would cost. With a subscription you do
not pay it, but it still helps to compare tasks.

If a program changes its format, the attempt is still valid. The tokens of the
task are used instead, and the report says that they were not measured.

## How this was tested

Continuous integration installs these versions and gives each program a task. A
small server ([tests/model_server.py](../tests/model_server.py)) takes the place
of the model: it asks the program to write a file and then says goodbye. The
test checks that the file reaches the branch and that the numbers are right.

The files in `tests/fixtures/` are what the programs printed in that situation,
without the paths of my computer.

If a login has expired, Codex and OpenCode stop with an error. Claude Code kept
trying for more than a minute in my test, so `timeout_minutes` is what stops it.

## The local agent

`agent = "local"` runs [local.py](../src/agent_dispatcher/local.py), a small
program that sends the task and the files of the repository to the model, and
writes the files that it answers. It cannot run commands, and it refuses to write
outside its copy. It is for small repositories: it sends 40,000 characters of
files at most.

It works with Ollama, llama.cpp, LM Studio, vLLM, Open WebUI and other servers
with the chat API of OpenAI. The `url` is the part before `/chat/completions`:

| Server | `url` |
| --- | --- |
| Ollama | `http://localhost:11434/v1` |
| llama.cpp | `http://localhost:8080/v1` |
| Open WebUI | `https://your-server/api` |

| In `arguments` | |
| --- | --- |
| `"--options", '{"temperature": 0.7}'` | Goes to the server with every question |
| `"--self-review"` | The agent reads its own work again before it finishes, twice at most |
| `"--plan"` | Uses the model as a planner and a coder |
| `"--team"` | Uses the model as a planner, a coder and a reviewer |

If your server needs a key, put it in the variable `LOCAL_MODEL_KEY` and add its
name to `environment`.
