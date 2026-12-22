# One agent or a team?

A common idea is to give each agent a role: one plans, one writes the code and one
reviews it. It sounds right, but each role uses tokens that one agent could spend
on trying again. This compares both, with the same model and the same limit of
tokens for each task.

> **There are no results yet.** The first ones, with a small model, are being
> collected.

## How it works

- **12 small tasks**, in [tasks.toml](tasks.toml), such as splitting a bill or
  reading amounts of money from several countries. Each one says exactly what is
  wanted, with special cases that are easy to miss.
- **Two examples are visible.** The agent sees them, and after a failure it is
  told which one failed and gets its discarded program back.
- **The hidden cases decide.** They come from the same text. The agent never sees
  them or their result. [solutions.py](solutions.py) has one right answer for
  each task, so all of them are possible.
- **Both ways go through the dispatcher.** One agent tries again until it passes
  the examples or runs out of tokens. The team does the same, but each attempt has
  a planner, a coder and a reviewer, and the coder can fix what the reviewer finds.

## The programs of the agents run apart

The model only writes text. [judge.py](judge.py) runs the programs with
[bubblewrap](https://github.com/containers/bubblewrap): no network, no variables,
no files except Python and the program, 20 seconds and 1 GB of memory. If it is
not installed, the comparison refuses to start.

It needs Linux. On Windows, use WSL.

## Run it

With [Ollama](https://ollama.com), llama.cpp, vLLM, Open WebUI or any server with
the chat API of OpenAI:

```bash
sudo apt install bubblewrap
pip install -e .
python bench/compare.py --url http://localhost:11434/v1 --model qwen3.5:4b \
  --options '{"temperature": 0.7, "max_tokens": 3000}' --server "Ollama, my laptop"
```

`--options` goes to the server with every question. Set `max_tokens`: a small model
sometimes starts an answer that never ends. If the server needs a key, put
it in the variable `LOCAL_MODEL_KEY`. The server needs a context of 16,000 tokens
or more. Ollama uses a shorter one unless you change it, and then the model does
not see the whole task.

Each result is saved, so you can stop it and continue later with the same command.
`python bench/report.py` joins the results of several models or computers in one
table. To try it without a model, use `--simulated`.

[evaluate.yml](../.github/workflows/evaluate.yml) runs it with Qwen3.5-4B on the
computers of GitHub. In a copy of this repository, start it from the Actions tab.

## What it cannot say

- With 12 tasks and 3 repeats, only a big difference means something.
- The tasks are one short Python file each. In a big project, a team could do
  better or worse.
- The roles use the same model. A team that mixes models is another question.
- The limit is checked between attempts, so the last one can go over it. The
  tables show the tokens that were really used.
- Times depend on the computer. Only compare them between runs on the same one.
