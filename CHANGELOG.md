# Changes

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
