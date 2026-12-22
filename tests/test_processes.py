import os
import sys
import time

import pytest

from agent_dispatcher.processes import Processes, Stopped


def test_nothing_starts_after_stopping(tmp_path):
    processes = Processes()
    processes.stop_all()
    command = [sys.executable, "-c", "open('started', 'w')"]
    with (tmp_path / "log").open("wb") as log, pytest.raises(Stopped):
        processes.run(command, tmp_path, os.environ, log, log, time.monotonic() + 20)
    assert not (tmp_path / "started").exists()
