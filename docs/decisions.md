# Decisions

**A check decides, not the agent.** Language models often report success when
something still fails. The exit code of a command does not have that problem. It
is only as good as the command: with a weak test, a wrong task passes.

**The note is the database.** People already look at the note and edit it, so a
second copy of the statuses would end up different. The cost is that attempts
and budgets are forgotten when the program stops.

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

**Failed attempts use the budget.** They cost as much as the good ones.

**Agents are stopped with their children.** An agent starts other programs, such
as tests and servers. Each one runs in its own process group, and the whole
group is stopped when the time ends or the attempt finishes. On Windows this
only works while the agent is still running.

**The prompt never goes through a shell.** The command is a list, so quotes and
symbols in a task are only text. Windows is the exception: it runs `.cmd` and
`.bat` files with a shell, and many tools installed with npm are `.cmd` files.
For those, `{prompt}` is rejected and the task goes through the input.

**Agents cannot share a folder.** Two agents editing the same files would mix
their changes, and the check of one would judge the work of the other.

**Choosing a task is a simple loop.** Every choice looks at all the tasks. With
6,000 tasks it takes one or two milliseconds, and an agent takes minutes.
