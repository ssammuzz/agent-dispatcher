"""Draws the results as two SVG files, for light and dark screens.

python bench/chart.py docs/evaluation results-1.jsonl results-2.jsonl
"""

import sys
from collections.abc import Callable, Iterable
from html import escape
from pathlib import Path

from report import Runs, load, solved_share, tokens_for_each_solved

STYLE = """
text { font: 13px system-ui, sans-serif; fill: var(--text); }
.title { font-size: 15px; font-weight: 600; }
.name { font-weight: 600; }
.soft { fill: var(--soft); }
.surface { fill: var(--surface); }
.grid { stroke: var(--grid); }
.model-0 { --mark: var(--first); } .model-1 { --mark: var(--second); }
.bar, .dot { fill: var(--mark); }
.interval { stroke: var(--mark); stroke-width: 2; }
svg { --surface: #ffffff; --text: #191919; --soft: #666666; --grid: #e4e4e4;
  --first: #257de0; --second: #f47230; }
@media (prefers-color-scheme: dark) { svg { --surface: #191919; --text: #efefef;
  --soft: #9c9c9c; --grid: #333333; --first: #338ced; --second: #e76624; } }
"""
WIDTH, LEFT, RIGHT, TOP, ROW = 720, 130, 620, 62, 28


def svg(height: float, description: str, parts: Iterable[str]) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" width="{WIDTH}"'
        f' height="{height}" role="img" aria-label="{escape(description)}">'
        f'<style>{STYLE}</style><rect class="surface" width="{WIDTH}" height="{height}" rx="8"/>'
        f"{''.join(parts)}</svg>\n"
    )


def text(x: float, y: float, content: str, style: str = "", anchor: str = "start") -> str:
    return f'<text x="{x}" y="{y}" class="{style}" text-anchor="{anchor}">{escape(content)}</text>'


def rows(runs: Runs, draw: Callable[[tuple[str, str], float], str]) -> tuple[list[str], float]:
    """One row for each way of working, under the name of its model."""
    parts, y = [], TOP
    models = list(dict.fromkeys(model for model, _ in runs))
    for number, model in enumerate(models):
        y += ROW
        parts.append(text(20, y, model, "name"))
        for way in (way for name, way in runs if name == model):
            y += ROW
            parts.append(text(20, y, way))
            parts.append(f'<g class="model-{number}">{draw((model, way), y - 4.5)}</g>')
        y += ROW / 2
    return parts, y


def solved_chart(runs: Runs) -> str:
    def place(share: float) -> float:
        return LEFT + (RIGHT - LEFT) * share

    def draw(key: tuple[str, str], y: float) -> str:
        share, low, high = solved_share(runs[key])
        return (
            f'<path class="interval" d="M{place(low):.1f} {y}H{place(high):.1f}"/>'
            f'<circle class="dot" cx="{place(share):.1f}" cy="{y}" r="6"/>'
            + text(WIDTH - 20, y + 4.5, f"{share:.0%}", "", "end")
        )

    parts, bottom = rows(runs, draw)
    grid = [
        f'<path class="grid" d="M{place(tick)} {TOP}V{bottom}"/>'
        + text(place(tick), bottom + 18, f"{tick:.0%}", "soft", "middle")
        for tick in (0, 0.25, 0.5, 0.75, 1)
    ]
    head = [
        text(20, 28, "Runs that were solved", "title"),
        text(20, 48, "The line is a 95 % interval, from choosing the tasks at random.", "soft"),
    ]
    return svg(bottom + 32, "Share of the runs that each way solved.", [*head, *grid, *parts])


def tokens_chart(runs: Runs) -> str:
    prices = {key: tokens_for_each_solved(results) for key, results in runs.items()}
    most = max(price for price in prices.values() if price)

    def draw(key: tuple[str, str], y: float) -> str:
        if not (price := prices[key]):
            return text(LEFT, y + 4.5, "None was solved", "soft")
        length = max(2, (RIGHT - LEFT) * price / most)
        # Only the end is round, because the start is the zero of the scale.
        bar = f"M{LEFT} {y - 9}h{length - 2:.1f}q2 0 2 2v14q0 2 -2 2h-{length - 2:.1f}z"
        label = text(round(LEFT + length + 8, 1), y + 4.5, f"{price:,.0f}")
        return f'<path class="bar" d="{bar}"/>{label}'

    parts, bottom = rows(runs, draw)
    head = [
        text(20, 28, "Tokens for each solved task", "title"),
        text(20, 48, "All the tokens, also those of the runs that failed.", "soft"),
    ]
    axis = f'<path class="grid" d="M{LEFT} {TOP}V{bottom}"/>'
    return svg(bottom + 6, "Tokens that each way used for each solved task.", [*head, axis, *parts])


def main() -> None:
    folder, *files = map(Path, sys.argv[1:])
    _, runs = load(files)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "solved.svg").write_text(solved_chart(runs), "utf-8")
    (folder / "tokens.svg").write_text(tokens_chart(runs), "utf-8")


if __name__ == "__main__":
    main()
