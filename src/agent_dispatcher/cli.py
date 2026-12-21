"""The command line."""

import argparse
import signal
import sys
from datetime import datetime
from pathlib import Path

from agent_dispatcher.board import Board
from agent_dispatcher.config import ConfigError, load_config
from agent_dispatcher.notes import NoteError, Status
from agent_dispatcher.runner import Runner


def main() -> int:
    """Return 0 if every task is done, 1 if some are left and 2 if a file is wrong."""
    parser = argparse.ArgumentParser(prog="agent-dispatcher", description=__package__.__doc__)
    parser.add_argument("note", type=Path, help="Markdown note with the tasks")
    parser.add_argument("--config", type=Path, default=Path("agents.toml"))
    parser.add_argument("--watch", action="store_true", help="keep waiting for new tasks")
    options = parser.parse_args()
    # The console of Windows cannot show every character of a note.
    sys.stdout.reconfigure(errors="backslashreplace")
    # Stop the agents too when something else ends this program.
    signal.signal(signal.SIGTERM, signal.default_int_handler)

    try:
        runner = Runner(options.note, load_config(options.config), _say)
        runner.run(options.watch)
    except (ConfigError, NoteError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        _say("Stopped. The unfinished tasks are ready again")
    return _summary(runner.board)


def _say(message: str) -> None:
    print(f"{datetime.now():%H:%M:%S} {message}", flush=True)


def _summary(board: Board) -> int:
    left = [task for task in board.tasks.values() if task.status != Status.DONE]
    print(f"\n{len(board.tasks) - len(left)} of {len(board.tasks)} tasks are done")
    for task in left:
        reason = "blocked" if task.status == Status.BLOCKED else board.why_not(task)
        print(f"- {task.id}: {reason}")
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main())
