"""Draws the results as two SVG files, for light and dark screens.

python bench/chart.py results-folder bench-results/results.jsonl
"""

import sys
from collections.abc import Iterable
from html import escape
from pathlib import Path

from report import WAYS, Result, Runs, load

STYLE = """
text { font: 13px system-ui, sans-serif; fill: var(--text); }
.title { font-size: 15px; font-weight: 600; }
.soft { fill: var(--soft); }
.surface { fill: var(--surface); }
.grid { stroke: var(--grid); }
.median { stroke: var(--text); stroke-width: 2; }
.way-0 { --mark: var(--first); } .way-1 { --mark: var(--third); }
.way-2 { --mark: var(--fourth); } .way-3 { --mark: var(--second); }
.mark { stroke: var(--mark); stroke-width: 2; fill: var(--surface); }
.solved { fill: var(--mark); }
svg { --surface: #ffffff; --text: #191919; --soft: #666666; --grid: #e4e4e4;
  --first: #257de0; --second: #f47230; --third: #00b894;
  --fourth: #f2a600; }
@media (prefers-color-scheme: dark) { svg { --surface: #191919; --text: #efefef;
  --soft: #9c9c9c; --grid: #333333; --first: #338ced; --second: #e76624;
  --third: #00a888; --fourth: #d28e05; } }
"""


def svg(width: int, height: int, description: str, parts: Iterable[str]) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}"'
        f' height="{height}" role="img" aria-label="{escape(description)}">'
        f'<style>{STYLE}</style><rect class="surface" width="{width}" height="{height}" rx="8"/>'
        f"{''.join(parts)}</svg>\n"
    )


def text(x: float, y: float, content: str, style: str = "", anchor: str = "start") -> str:
    return f'<text x="{x}" y="{y}" class="{style}" text-anchor="{anchor}">{escape(content)}</text>'


def mark(x: float, y: float, result: Result) -> str:
    solved = " solved" if result.solved else ""
    return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" class="mark{solved}"/>'


def legend(x: float, y: float) -> list[str]:
    """Filled or empty. The two ways are named next to their marks."""
    return [
        f'<g class="way-0"><circle cx="{x}" cy="{y - 4}" r="5" class="mark solved"/>'
        f'<circle cx="{x + 92}" cy="{y - 4}" r="5" class="mark"/></g>',
        text(x + 12, y, "Solved", "soft"),
        text(x + 104, y, "Not solved", "soft"),
    ]


def tasks_chart(runs: Runs) -> str:
    """One mark for each run: which tasks were solved, and by whom."""
    names = list(dict.fromkeys(result.task for results in runs.values() for result in results))
    left, top, row, column = 110, 100, 26, 150
    width, height = left + column * len(runs) + 20, top + row * len(names) + 14
    parts = [text(20, 30, "Which tasks were solved", "title"), *legend(25, 54)]
    for index, (model, way) in enumerate(runs):
        x = left + column * index
        parts += [text(x, 78, way), text(x, 92, model, "soft")]
    for line, name in enumerate(names):
        y = top + row * line + 16
        parts.append(f'<path class="grid" d="M20 {y - 17.5}H{width - 20}"/>')
        parts.append(text(20, y, name))
        for index, ((_, way), results) in enumerate(runs.items()):
            mine = sorted((r for r in results if r.task == name), key=lambda r: r.repeat)
            marks = [
                mark(left + column * index + 6 + 20 * number, y - 4, result)
                for number, result in enumerate(mine)
            ]
            parts.append(f'<g class="way-{WAYS.index(way)}">{"".join(marks)}</g>')
    return svg(width, height, "For each task, which of the repeated runs were solved.", parts)


def tokens_chart(runs: Runs) -> str:
    """One mark for each run: how many tokens it used."""
    most = max(result.tokens for results in runs.values() for result in results)
    step = next(size for size in (1_000, 2_000, 5_000, 10_000, 20_000, 50_000) if most / size <= 6)
    ticks = range(0, most + step, step)
    left, right, top, row = 190, 680, 76, 54
    height = top + row * len(runs) + 36

    def place(tokens: float) -> float:
        return left + (right - left) * tokens / ticks[-1]

    parts = [text(20, 30, "Tokens used in each run", "title"), *legend(25, 54)]
    for tick in ticks:
        x = place(tick)
        parts.append(f'<path class="grid" d="M{x:.1f} {top}V{height - 34}"/>')
        parts.append(text(x, height - 16, f"{tick:,}", "soft", "middle"))
    for index, ((model, way), results) in enumerate(runs.items()):
        y = top + row * index + row / 2
        parts += [text(20, y, way), text(20, y + 16, model, "soft")]
        ordered = sorted(results, key=lambda result: result.tokens)
        # Marks that would touch go to another height.
        marks, ends = [], [float("-inf")] * 3
        for result in ordered:
            x = place(result.tokens)
            free = next((lane for lane in (1, 0, 2) if x - ends[lane] >= 12), None)
            lane = free if free is not None else min(range(3), key=ends.__getitem__)
            ends[lane] = x
            marks.append(mark(x, y + (lane - 1) * 12, result))
        parts.append(f'<g class="way-{WAYS.index(way)}">{"".join(marks)}</g>')
        middle = ordered[len(ordered) // 2].tokens
        parts.append(f'<path class="median" d="M{place(middle):.1f} {y - 23}V{y + 23}"/>')
    parts.append(text(700, 54, "The line is the median", "soft", "end"))
    return svg(720, height, "How many tokens each run used, for each way of working.", parts)


def main() -> None:
    folder, *files = map(Path, sys.argv[1:])
    _, runs = load(files)
    (folder / "tasks.svg").write_text(tasks_chart(runs), "utf-8")
    (folder / "tokens.svg").write_text(tokens_chart(runs), "utf-8")


if __name__ == "__main__":
    main()
