# One agent or a team?

A common idea is to give each agent a role: one plans, one writes the code and one
reviews it. It sounds right, but each role uses tokens that one agent could spend
on trying again. This compares both, with the same model and the same limit of
tokens for each task.

**[The results](../docs/evaluation.md)**, with 1,200 runs of two models. The data is in
[results/](results).

## How it works

- **12 small tasks**, in [tasks.toml](tasks.toml), such as splitting a bill or
  reading amounts of money from several countries. Each one says exactly what is
  wanted, with special cases that are easy to miss.
- **Two examples are visible.** The agent sees them, and after a failure it is
  told which one failed and gets its discarded program back.
- **The hidden cases decide.** They come from the same text. The agent never sees
  them or their result. [solutions.py](solutions.py) has one right answer for
  each task, so all of them are possible.
- **Every way of working goes through the dispatcher.** An attempt that fails the
  examples is discarded, and there is another one until the tokens end.

| Way | What happens in each attempt |
| --- | --- |
| `one agent` | It writes the program |
| `clean retries` | The same, but after a failure it does not see its discarded program |
| `self-review` | It writes the program, and reads it again against the task, twice at most |
| `plan first` | A planner says what to do, and a coder writes the program |
| `team` | The same, and then a reviewer looks for mistakes and the coder can fix them |

The three in the middle say which part of a team helps. They were added after seeing the
first results of the other two.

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
`report.py` joins the results of several models or computers in one table, `chart.py`
draws them, and `reviews.py` says if the reviews helped. To try it without a model, use
`--simulated`.

[evaluate.yml](../.github/workflows/evaluate.yml) runs it with Qwen3.5-4B on the
computers of GitHub. In a copy of this repository, start it from the Actions tab.

## What it cannot say

- With 12 tasks, only a big difference means something. Three repeats were not
  enough: with ten, the order of the ways changed.
- The tasks are one short Python file each. In a big project, a team could do
  better or worse.
- The roles use the same model. A team that mixes models is another question.
- The limit is checked between attempts, so the last one can go over it. The
  tables show the tokens that were really used.
- Times depend on the computer. Only compare them between runs on the same one.
