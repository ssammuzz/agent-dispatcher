"""Runs the cases of one task on the files of the current folder.

python cases.py duration visible
"""

import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ERRORS = {"ValueError": ValueError, "KeyError": KeyError}


def failures(task: str, kind: str, names: dict) -> list[str]:
    """What went wrong, one line for each case."""
    cases = tomllib.loads((HERE / "tasks.toml").read_text("utf-8"))[task][kind]
    found = []
    for call, expected in cases:
        try:
            result = eval(call, names)
        except Exception as error:
            if expected in ERRORS and isinstance(error, ERRORS[expected]):
                continue
            found.append(f"{call} raised {type(error).__name__}: {error}")
            continue
        if expected in ERRORS:
            found.append(f"{call} returned {result!r}, but it must raise {expected}")
        elif result != eval(expected):
            found.append(f"{call} returned {result!r}, not {expected}")
    return found


def main() -> int:
    task, kind = sys.argv[1:]
    sys.dont_write_bytecode = True
    names: dict = {}
    file = Path(f"{task}.py")
    exec(compile(file.read_text("utf-8"), file, "exec"), names)
    found = failures(task, kind, names)
    print("\n".join(found))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
