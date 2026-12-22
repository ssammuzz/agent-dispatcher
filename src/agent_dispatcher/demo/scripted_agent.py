"""Stands in for an AI agent. It reads the task and writes a file.

Its first version of greet.py is wrong. It fixes it when the task says what failed.
"""

import json
import sys
import time
from pathlib import Path

task = sys.stdin.read()
time.sleep(1)
if "greet.py" in task:
    right = "f'Hello, {name}'"
    answer = right if "A previous attempt was discarded" in task else "name"
    Path("greet.py").write_text(f"def greet(name):\n    return {answer}\n")
elif "shout.py" in task:
    Path("shout.py").write_text("def shout(text):\n    return text.upper()\n")
else:
    Path("guide.md").write_text("Call `greet('Ana')` or `shout('hello')`.\n")

print("I finished the task!")
# The dispatcher reads this line. The numbers are invented, like everything in this demo.
print(json.dumps({"usage": {"input": 900 + len(task), "output": 120}}))
