"""Finds out if the reviews helped, from everything that the agents wrote.

    python bench/reviews.py bench/results/qwen3.5-4b/attempts.jsonl.gz

Each line of the file is one attempt. This runs the program from before the review and the one
from after it with all the cases, in the sandbox, and compares that with what the review said.
"""

import gzip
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


def programs(task: str, text: str) -> list[str]:
    """The versions of the program in a text. The last one is the one that stays."""
    found = ANSWER.finditer(text)
    return [match["content"] for match in found if match["path"].strip("`*") == f"{task}.py"]


def reviews(attempts: Iterable[dict], trusted: bool = False) -> dict[str, Counter]:
    """What happened to each reviewed program, for each way of working."""
    counts: dict[str, Counter] = {}
    for attempt in attempts:
        task = attempt["task"]
        before, reviewed, review = attempt["output"].partition("\nREVIEW\n")
        if not reviewed or not (versions := programs(task, before)):
            continue
        first = is_right(task, versions[-1], trusted)
        last = is_right(task, [*versions, *programs(task, review)][-1], trusted)
        count = counts.setdefault(attempt["way"], Counter())
        count[OUTCOMES[first, last]] += 1
        if "APPROVED" in review.partition("FILE:")[0]:
            count["Approved, and right" if first else "Approved, but wrong"] += 1
    return counts


def main() -> None:
    lines = gzip.decompress(Path(sys.argv[1]).read_bytes()).decode().splitlines()
    counts = reviews(map(json.loads, lines))
    print(f"| The program of each attempt | {' | '.join(counts)} |")
    print(f"| --- |{' --- |' * len(counts)}")
    for name in [*OUTCOMES.values(), "Approved, and right", "Approved, but wrong"]:
        print(f"| {name} | {' | '.join(str(count[name]) for count in counts.values())} |")


if __name__ == "__main__":
    main()
