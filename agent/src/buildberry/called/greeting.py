"""What the agent says to "hi" and "bye". It's said at once, without asking Claude."""

import re

from .calls import Call

_HELLO = ("Bolo.", "Main yahin hoon.", "Haan, sun raha hoon.")
"""After the greeting. Each greeting in a meeting gets the next one."""


def greet(call: Call, name: str | None, number: int) -> str:
    """The greeting that came, given back to who said it. `number` counts the greetings before it."""
    if call.kind == "bye":
        return f"Bye, {name}!" if name else "Bye!"
    said = re.sub(r"\W+", " ", call.words).strip().lower()
    hello = said.capitalize() if said in ("namaste", "hello") or said.startswith("good ") else "Hi"
    return f"{hello}, {name}! {_HELLO[number % len(_HELLO)]}" if name else f"{hello}! {_HELLO[number % len(_HELLO)]}"
