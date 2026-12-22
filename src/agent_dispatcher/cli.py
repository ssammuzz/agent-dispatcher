"""The command line."""

import argparse
import json
import signal
import sys
import time
from datetime import datetime
from pathlib import Path

from agent_dispatcher.board import Board
from agent_dispatcher.config import ConfigError, load_config
from agent_dispatcher.dashboard import Dashboard
from agent_dispatcher.history import AlreadyRunning, History
from agent_dispatcher.notes import NoteError, Status
from agent_dispatcher.report import as_data, as_table, summarize
from agent_dispatcher.runner import Runner
from agent_dispatcher.start import create_demo, create_files
from agent_dispatcher.workspace import GitError


def main() -> int:
    """Return 0 if every task is done, 1 if some are left and 2 if something is wrong."""
    options = _parser().parse_args()
    # The console of Windows cannot show every character of a note.
    sys.stdout.reconfigure(errors="backslashreplace")
    # Stop the agents too when something else ends this program.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        return options.function(options)
    except (AlreadyRunning, ConfigError, GitError, NoteError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agent-dispatcher", description=__package__.__doc__)
    commands = parser.add_subparsers(required=True, metavar="command")

    def add(name: str, function, help: str, note: bool = False, config: bool = False):
        command = commands.add_parser(name, help=help, description=help)
        command.set_defaults(function=function)
        if note:
            command.add_argument("note", type=Path, nargs="?", default=Path("tasks.md"))
        if config:
            command.add_argument("--config", type=Path, default=Path("agents.toml"))
        return command

    run = add("run", _run, "work on the tasks of a note", note=True, config=True)
    run.add_argument("--watch", action="store_true", help="keep waiting for new tasks")
    dashboard = add("dashboard", _dashboard, "show the work on a web page", note=True, config=True)
    dashboard.add_argument("--port", type=int, default=8420)
    report = add("report", _report, "show the results of each agent", config=True)
    report.add_argument("--json", action="store_true")
    add("init", _init, "create tasks.md and agents.toml in this folder")
    demo = add("demo", _demo, "try it with agents that are a script, without accounts")
    demo.add_argument("--folder", type=Path, default=Path("agent-dispatcher-demo"))
    return parser


def _run(options: argparse.Namespace) -> int:
    return _work(Runner(options.note, load_config(options.config), _say), options.watch)


def _work(runner: Runner, watch: bool = False) -> int:
    try:
        runner.run(watch)
    except KeyboardInterrupt:
        _say("Stopped. The unfinished tasks are ready again")
    return _summary(runner.board, runner.config.branch)


def _dashboard(options: argparse.Namespace) -> int:
    with Dashboard(options.note, load_config(options.config), options.port) as dashboard:
        print(f"Open {dashboard.url} in your browser. Press Ctrl+C to close it.", flush=True)
        try:
            dashboard.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


def _report(options: argparse.Namespace) -> int:
    path = load_config(options.config).state / "history.db"
    if not path.is_file():
        raise ConfigError("there is nothing to show yet: use the run command first")
    reports = summarize(History(path))
    print(json.dumps(as_data(reports), indent=2) if options.json else as_table(reports))
    return 0


def _init(_options: argparse.Namespace) -> int:
    for path in create_files(Path()):
        print(f"Created {path}")
    print("Write your tasks and a check, and use: agent-dispatcher run")
    return 0


def _demo(options: argparse.Namespace) -> int:
    note, config = create_demo(options.folder)
    result = _work(Runner(note, load_config(config), _say))
    print(f"\nEverything is in {options.folder}. To see it on a web page:")
    print(f"  cd {options.folder}\n  agent-dispatcher dashboard")
    return 0 if result in (0, 1) else result


def _say(message: str) -> None:
    print(f"{datetime.now():%H:%M:%S} {message}", flush=True)


def _summary(board: Board, branch: str) -> int:
    left = [task for task in board.tasks.values() if task.status != Status.DONE]
    print(f"\n{len(board.tasks) - len(left)} of {len(board.tasks)} tasks are done")
    for task in left:
        blocked = task.status == Status.BLOCKED
        print(f"- {task.id}: {'blocked' if blocked else board.why_not(task, time.monotonic())}")
    print(f"The finished work is in the Git branch {branch}")
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main())
