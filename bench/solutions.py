"""One right answer for each task, to prove that the hidden cases are possible.

They are never shown to an agent. ``compare.py --simulated`` also uses them.
"""

SOLUTIONS = {
    "duration": """\
import re


def seconds(text):
    match = re.fullmatch(
        r"\\s*(?:([0-9]+)h)?\\s*(?:([0-9]+)m)?\\s*(?:([0-9]+)s)?\\s*", text, re.IGNORECASE
    )
    if not match or not any(match.groups()):
        raise ValueError(f"not a duration: {text!r}")
    hours, minutes, rest = (int(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + rest
""",
    "pages": """\
def join(text):
    if not text.strip():
        return ""
    pages = set()
    for part in text.split(","):
        first, _, last = part.partition("-")
        first = int(first)
        last = int(last) if last.strip() else first
        if last < first:
            raise ValueError(f"wrong range: {part}")
        pages.update(range(first, last + 1))
    ranges = []
    for page in sorted(pages):
        if ranges and ranges[-1][1] == page - 1:
            ranges[-1][1] = page
        else:
            ranges.append([page, page])
    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in ranges)
""",
    "split": """\
def split(cents, weights):
    total = sum(weights)
    if not total:
        raise ValueError("the weights add up to 0")
    shares = [cents * weight // total for weight in weights]
    lost = [cents * weight % total for weight in weights]
    order = sorted(range(len(weights)), key=lambda index: -lost[index])
    for index in order[: cents - sum(shares)]:
        shares[index] += 1
    return shares
""",
    "money": """\
import re


def cents(text):
    match = re.fullmatch(r"\\s*(?:[^\\W\\d_]+|[$€£])?\\s*([0-9][0-9.,]*)\\s*", text)
    if not match:
        raise ValueError(f"not an amount: {text!r}")
    number = match[1]
    symbols = re.findall(r"[.,]", number)
    decimals = ""
    if len(set(symbols)) == 2:
        number, _, decimals = number.rpartition(symbols[-1])
        thousands = symbols[0]
        if symbols[-1] in number:
            raise ValueError(f"not an amount: {text!r}")
    elif len(symbols) == 1 and not re.search(r"[.,][0-9]{3}$", number):
        number, _, decimals = number.partition(symbols[0])
        thousands = None
    else:
        thousands = symbols[0] if symbols else None
    if symbols and thousands is None and not decimals:
        raise ValueError(f"not an amount: {text!r}")
    if len(decimals) > 2 or (len(set(symbols)) == 2 and not decimals):
        raise ValueError(f"not an amount: {text!r}")
    if thousands:
        first, *groups = number.split(thousands)
        if not 1 <= len(first) <= 3 or any(len(group) != 3 for group in groups):
            raise ValueError(f"not an amount: {text!r}")
        number = number.replace(thousands, "")
    return int(number) * 100 + int(decimals.ljust(2, "0"))
""",
    "version": """\
import re


def bump(version, part):
    match = re.fullmatch(r"(\\d+)\\.(\\d+)\\.(\\d+)(?:-rc\\.(\\d+))?", version)
    if not match:
        raise ValueError(f"not a version: {version}")
    major, minor, patch = (int(number) for number in match.groups()[:3])
    rc = int(match[4]) if match[4] else None
    if part == "rc":
        if rc is None:
            return f"{major}.{minor}.{patch + 1}-rc.1"
        return f"{major}.{minor}.{patch}-rc.{rc + 1}"
    if part not in ("major", "minor", "patch"):
        raise ValueError(f"unknown part: {part}")
    if rc is not None:
        kind = "patch" if patch else "minor" if minor else "major"
        order = ["patch", "minor", "major"]
        if order.index(part) <= order.index(kind):
            return f"{major}.{minor}.{patch}"
    if part == "major":
        return f"{major + 1}.0.0"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"
""",
    "repeats": """\
from itertools import groupby


def shorten(lines):
    lines = [line.rstrip() for line in lines if line.strip()]
    counted = [(line, len(list(group))) for line, group in groupby(lines)]
    return [line if times == 1 else f"{line} (x{times})" for line, times in counted]
""",
    "words": """\
import re
from collections import Counter


def top(text, count):
    letter = r"[^\\W\\d_]"
    words = Counter(re.findall(rf"{letter}+(?:'{letter}+)*", text.lower()))
    return sorted(words.items(), key=lambda pair: (-pair[1], pair[0]))[:count]
""",
    "latest": """\
from datetime import datetime


def latest(orders):
    best = {}
    for order in orders:
        moment = datetime.fromisoformat(order["at"])
        if order["id"] not in best or moment >= best[order["id"]][0]:
            best[order["id"]] = (moment, order)
    return [order for _, order in best.values()]
""",
    "order": """\
def plan(steps):
    waiting = {name: set(before) for name, before in steps.items()}
    for before in steps.values():
        for name in before:
            waiting.setdefault(name, set())
    result = []
    while waiting:
        free = [name for name, before in waiting.items() if not before - set(result)]
        if not free:
            raise ValueError("there is no possible order")
        result.append(min(free))
        del waiting[result[-1]]
    return result
""",
    "template": """\
import re


def fill(text, values):
    def replace(match):
        if match[0] in ("{{", "}}"):
            return match[0][0]
        name, has_default, default = match[1].partition("|")
        value = values.get(name)
        if has_default and value is None:
            return default
        return str(values[name])

    return re.sub(r"\\{\\{|\\}\\}|\\{([^{}|]+(?:\\|[^}]*)?)\\}", replace, text)
""",
    "totals": """\
import csv
import io
from decimal import Decimal, InvalidOperation


def totals(text):
    result = {}
    for row in csv.DictReader(io.StringIO(text, newline="")):
        amount = row["amount"].strip()
        if not amount:
            continue
        try:
            number = Decimal(amount)
        except InvalidOperation:
            raise ValueError(f"not a number: {amount}") from None
        if not number.is_finite():
            raise ValueError(f"not a number: {amount}")
        city = row["city"].strip()
        result[city] = result.get(city, Decimal(0)) + number
    return result
""",
    "limit": """\
from collections import deque


def accepted(times, limit, window):
    recent = deque()
    result = []
    for time in times:
        while recent and time - recent[0] >= window:
            recent.popleft()
        if len(recent) < limit:
            recent.append(time)
            result.append(time)
    return result
""",
}
