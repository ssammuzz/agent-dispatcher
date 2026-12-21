"""Stands in for an AI agent, so the example needs no account and costs nothing.

It reads the task and writes a file. Its first version of greet.py is wrong.
"""

import sys
from pathlib import Path

task = sys.stdin.read()
if "greet.py" in task:
    code = Path("greet.py")
    greeting = "f'Hello, {name}'" if code.exists() else "name"
    code.write_text(f"def greet(name):\n    return {greeting}\n")
else:
    Path("guide.md").write_text("Call `greet('Ana')` to get `Hello, Ana`.\n")
print("I finished the task!")
