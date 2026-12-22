"""Decides if the program of a task is right, without trusting the program.

    python bench/judge.py duration visible

An agent wrote the program, so it runs with bubblewrap: it has no network, no variables and no
files except Python and itself, and limits of time and memory. That needs Linux, or WSL on Windows.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
SECONDS = 20
LIMITS = ("--as=1073741824", f"--cpu={SECONDS}", "--fsize=1000000", "--nofile=64")


class NoSandbox(Exception):
    """This computer cannot run the program of an agent safely."""


def cases(task: str, kind: str) -> list[list[str]]:
    return tomllib.loads((HERE / "tasks.toml").read_text("utf-8"))[task][kind]


def sandbox(file: Path) -> list[str]:
    """The command that runs cases.py on the file, apart from everything else."""
    if missing := [name for name in ("bwrap", "prlimit") if not shutil.which(name)]:
        raise NoSandbox(f"{missing[0]} is not installed. In Debian or Ubuntu, install bubblewrap")
    python, prefix = Path(sys.executable).resolve(), Path(sys.base_prefix).resolve()
    command = ["prlimit", *LIMITS, "bwrap", "--unshare-all", "--die-with-parent", "--new-session"]
    command += ["--cap-drop", "ALL", "--clearenv", "--setenv", "LD_LIBRARY_PATH", f"{prefix}/lib"]
    command += ["--ro-bind", "/usr", "/usr", "--ro-bind", str(prefix), str(prefix)]
    for folder in ("/bin", "/lib", "/lib64"):
        if os.path.islink(folder):
            command += ["--symlink", os.readlink(folder), folder]
        elif os.path.isdir(folder):
            command += ["--ro-bind", folder, folder]
    command += ["--proc", "/proc", "--dev", "/dev", "--size", "10000000", "--tmpfs", "/tmp"]
    # The rest of this folder has the hidden cases and the solutions.
    command += ["--ro-bind", str(HERE / "cases.py"), "/work/cases.py"]
    command += ["--ro-bind", str(file.resolve()), f"/work/{file.name}", "--chdir", "/work"]
    command += ["--remount-ro", "/"]
    return [*command, str(python), "-I", "-B", "cases.py", file.name]


def judge(file: Path, kind: str, trusted: bool = False) -> tuple[bool, str]:
    """Whether the program passes the cases, and what to tell the agent.

    Only the solutions of this folder are ``trusted``. They run without the sandbox.
    """
    if not file.is_file():
        return False, f"{file.name} does not exist"
    data = json.dumps(cases(file.stem, kind)).encode()
    command = [sys.executable, str(HERE / "cases.py"), str(file)] if trusted else sandbox(file)
    with tempfile.TemporaryFile() as output:
        try:
            result = subprocess.run(
                command, input=data, stdout=output, stderr=output, timeout=SECONDS * 1.5
            )
        except subprocess.TimeoutExpired:
            return False, "it took too long"
        output.seek(0)
        text = output.read().decode("utf-8", "replace").strip()
        if result.returncode and not text:
            text = "it went over a limit of time or memory"
        return result.returncode == 0, text


def main() -> int:
    task, kind, *trusted = sys.argv[1:]
    try:
        right, text = judge(Path(f"{task}.py"), kind, trusted == ["trusted"])
    except NoSandbox as error:
        raise SystemExit(str(error)) from None
    print(text)
    return 0 if right else 1


if __name__ == "__main__":
    sys.exit(main())
