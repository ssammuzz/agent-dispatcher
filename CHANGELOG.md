# Changes

## Unreleased

- The report of the evaluation, its charts and `bench/report.py` show percentages and points with one
  decimal. No result changed.
  [What changed in the report](docs/evaluation.md#changes-to-this-report).

## 0.6.0

- [The first results with real models](docs/evaluation.md): 1,200 runs, with their data.
- `show_discarded` says if the next attempt sees the discarded change. Local models do
  not see it by default, because the small one copied it with the same mistake.
- `bench/` has one more way of working, `clean retries`, and compares the ways of a small
  model with one agent of a larger one. The charts show the solved runs and the tokens.

## 0.5.0

- Security: the check and the setup no longer get the variables of `environment`.
  They run code that an agent could have written, and that code could read a key.
- Security: the local agent does not send its key to another address if the server
  redirects it.

## 0.4.0

- The local agent can review its own work with `--self-review`, or have only a
  planner with `--plan`.
- `bench/` compares those too, to know which part of a team helps.
- `bench/reviews.py` finds out if the reviews helped.

## 0.3.0

- The next attempt gets the discarded change, if it is short, together with the
  reason. The change is also in the logs and in the dashboard.
- The local agent sends any option to the server, with `--options`. It replaces
  `--temperature`.
- `{attempt}` in the command of an agent is the number of the attempt.
- `bench/` runs the programs of the agents in a sandbox, and saves how long the
  model took, the attempts and the tokens of each result.

## 0.2.0

- Claude Code, Codex, OpenCode and local models work with one line of settings,
  and the tool reads what they used.
- Each attempt works in its own copy of the repository. Finished work is joined
  in a separate branch and checked again if other work arrived meanwhile.
- The history is saved in SQLite: a crash does not lose or repeat work, and the
  limits of tokens and dollars are for 24 hours instead of one run.
- An agent can do several tasks at the same time.
- The next attempt is told why the last one failed.
- An agent that does not work is paused, and its tasks stay ready.
- Agents only get the variables that they need, and `protected` files cannot be
  changed.
- New commands: `run`, `dashboard`, `report`, `init` and `demo`.
- `bench/` compares one agent with a team of three. It has no results yet.

It is not compatible with 0.1.0. `folder` is now `repository`, `budget` is
`tokens_per_day`, and `cleanup` is no longer needed.

## 0.1.0

First version: tasks in a note, one folder for each agent and a check that
decides.
