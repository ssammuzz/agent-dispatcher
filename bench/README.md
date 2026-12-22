# One agent or a team?

A common idea is to give each agent a role: one plans, one writes the code and one
reviews it. It sounds right, but each role uses tokens that one agent could spend
on trying again. This compares both, with the same model and the same limit of
tokens for each task.

> **There are no results yet.** The comparison works with fixed answers, which
> say nothing about AI. It has not been run with a real model.

## How it works

- **12 small tasks**, in [tasks.toml](tasks.toml), such as splitting a bill or
  reading amounts of money from several countries. Each one says exactly what is
  wanted, with special cases that are easy to miss.
- **Two examples are visible.** The agent sees them, and after a failure it is
  told which one failed.
- **The hidden cases decide.** They come from the same text. The agent never sees
  them or their result. [solutions.py](solutions.py) has one right answer for
  each task, so all of them are possible.
- **Both ways go through the dispatcher.** One agent tries again until it passes
  the examples or runs out of tokens. The team does the same, but each attempt has
  a planner, a coder and a reviewer, and the coder can fix what the reviewer finds.

## Run it

With [Ollama](https://ollama.com) or any server with the chat API of OpenAI:

```bash
pip install -e .
python bench/compare.py --url http://localhost:11434/v1 --model qwen3.5:4b
```

The server needs a context of 16,000 tokens or more. Ollama uses a shorter one
unless you change it, and then the model does not see the whole task.

It saves each result, so you can stop it and continue later with the same command.
To try it without a model, use `--simulated`.

The agents write programs, and the comparison runs them on your computer without a
sandbox.

## What it cannot say

- With 12 tasks and 3 repeats, only a big difference means something.
- The tasks are one short Python file each. In a big project, a team could do
  better or worse.
- The roles use the same model. A team that mixes models is another question.
- The limit is checked between attempts, so the last one can go over it. The
  table shows the tokens that were really used.
