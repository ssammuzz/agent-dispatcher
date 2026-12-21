import sys

sys.path.insert(0, ".")
sys.dont_write_bytecode = True

from greet import greet  # noqa: E402

assert greet("Ana") == "Hello, Ana"
