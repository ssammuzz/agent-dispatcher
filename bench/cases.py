"""Runs a program with some cases. The program was written by an agent, so judge.py calls
this inside a sandbox, with the cases as JSON in the input.
"""

import json
import sys
from pathlib import Path

ERRORS = {"ValueError": ValueError, "KeyError": KeyError}


def failures(cases: list[list[str]], names: dict) -> list[str]:
    """What went wrong, one line for each case."""
    found = []
    for call, expected in cases:
        try:
            result = eval(call, names)
        except (Exception, SystemExit) as error:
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
    file = Path(sys.argv[1])
    names: dict = {}
    try:
        exec(compile(file.read_text("utf-8"), file.name, "exec"), names)
    except SystemExit:
        # Without this, a program that stops by itself would look right.
        print(f"{file.name} ended the program")
        return 1
    found = failures(json.load(sys.stdin), names)
    print("\n".join(found))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
