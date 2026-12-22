# Decisions

**A check decides, not the agent.** Language models often report success when
something still fails. The exit code of a command does not have that problem. It
is only as good as the command: with a weak test, a wrong task passes. An agent
could also change the test, so `protected` exists.

**The note has the statuses and SQLite has the attempts.** People already look at
the note and edit it, so a person can always change a status by hand and be
right. The history answers other questions: how many times a task has failed, what
it used, and what was halfway when the power went out.

**Every attempt has its own copy.** The first version gave each agent a folder and
a cleanup command, and a failed attempt could still leave a mess. Now each attempt
uses a [Git worktree](https://git-scm.com/docs/git-worktree), which is a second
folder of the same repository. Throwing it away is always safe, and two agents can
work on the same repository.

**Finished work goes to another branch.** The tool never touches your files or the
branch that you are using. If a check was too weak, nothing has reached your work.

**Work is joined one at a time, and checked again.** If nothing changed since the
copy was made, the first check is enough. If other work arrived, both are joined
in the copy and the check runs once more. Then the branch moves with one Git
command, which refuses if the branch is not where it was. A crash can happen before
or after that command, but not in the middle.

**The commit is written down before joining it.** After a crash, the next run asks
Git if the branch has that commit. If it does, the task is done, even if nobody
had time to tick it.

**An agent that does not work is not a failed task.** With an expired login, three
quick errors would block every task of the note. When the program itself ends with
an error, the task stays ready, and after three in a row the agent rests for 15
minutes. An agent that ends well but does bad work does use up an attempt.

**The next attempt knows what went wrong.** It gets the reason and the end of the
output of the check. A new attempt with the same words tends to end in the same
mistake. It also gets the discarded change, if it is short: its copy was deleted,
and the agent would have to guess what it did. Local models are the exception, because
[a small one copied it](evaluation.md) in most of its attempts.

**Real tokens count, and estimates fill the gaps.** Before a task starts, the
only number is the estimate, so that is what is reserved. At the end, the agent
says what it used. Tokens from the cache count like the others, although they are
cheaper. The limit is for the last 24 hours, so closing the program does not
reset it.

**Agents get a short list of variables.** A terminal often has keys that have
nothing to do with the task. Taking them all by default would be easier to use,
and nobody would notice the risk.

**One character changes.** Saving a status replaces the character inside the
box. The rest of the file stays as the person wrote it, including the line
endings. The new version is written to another file and swapped in, so Obsidian
never reads half a note.

**A mistake in the note does not stop the work.** With `--watch`, the note is
read while someone is still typing. The tool says what is wrong, keeps the last
good version and reads it again a second later. At the start, when no agent is
working yet, the same mistake stops the program.

**Statuses are saved before reading changes.** If the note cannot be written for
a moment, a finished task would still look pending and would be done twice. The
tool keeps the status and does not read the note until it is saved.

**Agents are stopped with their children.** An agent starts other programs, such
as tests and servers. Each one runs in its own process group, and the whole
group is stopped when the time ends or the attempt finishes. On Windows this
only works while the agent is still running.

**The prompt never goes through a shell.** The command is a list, so quotes and
symbols in a task are only text. Windows is the exception: it runs `.cmd` and
`.bat` files with a shell, and many tools installed with npm are `.cmd` files.
For those, `{prompt}` is rejected and the task goes through the input.

**The dashboard only reads.** It listens on this computer, rejects requests with
another host name, and has no buttons that change anything. The note is already
where changes are made.

**Choosing a task is a simple loop.** Every choice looks at all the tasks. With
6,000 tasks it takes a few milliseconds, and an agent takes minutes.

## What is not here

- **Several computers.** The lock and the history are files on one computer. That
  is enough for the agents that one laptop can run.
- **A real sandbox.** The copies avoid accidents, not attacks. Codex has its own
  sandbox and it is turned on. For the others, use a container or a separate user.
  `bench/` does have one, because it runs whatever a small model writes.
- **An agent that divides the work.** A person writes the tasks. In
  [the evaluation](evaluation.md), adding roles did not clearly help.
