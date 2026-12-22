"""Finds out if the reviews helped, from everything that the agents wrote.

    python bench/reviews.py bench/results/qwen3.5-4b/attempts.jsonl

Each line of the file is one attempt. This runs the first program of each attempt and the last
one with all the cases, in the sandbox, and compares that with what the review said.
"""

import json
import sys
import tempfile
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from judge import judge

from agent_dispatcher.local import ANSWER

OUTCOMES = {
    (True, True): "It was right, and it stayed right",
    (True, False): "It was right, and the review broke it",
    (False, True): "It was wrong, and the review fixed it",
    (False, False): "It was wrong, and it stayed wrong",
}


def is_right(task: str, program: str, trusted: bool) -> bool:
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / f"{task}.py"
        file.write_text(program, "utf-8")
        return all(judge(file, kind, trusted)[0] for kind in ("visible", "hidden"))


def reviews(attempts: Iterable[dict], trusted: bool = False) -> dict[str, Counter]:
    """What happened to each reviewed program, for each way of working."""
    counts: dict[str, Counter] = {}
    for attempt in attempts:
        programs = [match["content"] for match in ANSWER.finditer(attempt["output"])]
        if not programs or "\nREVIEW\n" not in attempt["output"]:
            continue
        first = is_right(attempt["task"], programs[0], trusted)
        last = is_right(attempt["task"], programs[-1], trusted)
        count = counts.setdefault(attempt["way"], Counter())
        count[OUTCOMES[first, last]] += 1
        verdict = attempt["output"].split("\nREVIEW\n", 1)[1].partition("FILE:")[0]
        if "APPROVED" in verdict:
            count["Approved, and right" if first else "Approved, but wrong"] += 1
    return counts


def main() -> None:
    lines = Path(sys.argv[1]).read_text("utf-8").splitlines()
    counts = reviews(map(json.loads, lines))
    print(f"| The first program of each attempt | {' | '.join(counts)} |")
    print(f"| --- |{' --- |' * len(counts)}")
    for name in [*OUTCOMES.values(), "Approved, and right", "Approved, but wrong"]:
        print(f"| {name} | {' | '.join(str(count[name]) for count in counts.values())} |")


if __name__ == "__main__":
    main()
