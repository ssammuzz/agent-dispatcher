"""Runs programs that can be stopped together with everything they started."""

import os
import signal
import subprocess
import threading
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import BinaryIO

TOO_LONG = "it took too long"


class Stopped(Exception):
    """The program did not finish because everything is being stopped."""


class Processes:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running: set[subprocess.Popen] = set()
        self._stopped = False

    def run(
        self,
        command: Sequence[str],
        folder: Path,
        environment: Mapping[str, str],
        output: BinaryIO,
        errors: BinaryIO,
        deadline: float,
        text: str = "",
    ) -> str | None:
        """Run the program and return what went wrong, or None if it went well."""
        with self._lock:
            if self._stopped:
                raise Stopped
            process = subprocess.Popen(
                command,
                cwd=folder,
                env=environment,
                stdin=subprocess.PIPE,
                stdout=output,
                stderr=errors,
                # Its own group, so that its children can be stopped too.
                start_new_session=os.name != "nt",
            )
            self._running.add(process)
        try:
            process.communicate(text.encode("utf-8"), max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            return TOO_LONG
        finally:
            # Also after a normal end, because an agent can leave servers running.
            _stop(process)
            with self._lock:
                self._running.discard(process)
        if self._stopped:
            raise Stopped
        return f"exit code {process.returncode}" if process.returncode else None

    def stop_all(self) -> None:
        """Stop what is running and refuse to start anything else."""
        with self._lock:
            self._stopped = True
            for process in self._running:
                _stop(process)


def _stop(process: subprocess.Popen) -> None:
    if os.name == "nt":
        command = ["taskkill", "/F", "/T", "/PID", str(process.pid)]
        subprocess.run(command, capture_output=True)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass  # Nothing is left in the group.
    process.wait()
