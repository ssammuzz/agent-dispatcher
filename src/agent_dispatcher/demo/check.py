"""Decides if a task of the demo is right. The agents cannot change it."""

import sys

sys.path.insert(0, ".")
sys.dont_write_bytecode = True

if sys.argv[1] == "greet":
    from greet import greet

    result = greet("Ana")
    assert result == "Hello, Ana", f"greet('Ana') returned {result!r}, not 'Hello, Ana'"
else:
    from shout import shout

    result = shout("hello")
    assert result == "HELLO", f"shout('hello') returned {result!r}, not 'HELLO'"
