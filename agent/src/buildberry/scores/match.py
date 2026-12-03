"""Finds which things in two lists are about the same talk, by the lines they come from and never by their words."""

from collections.abc import Callable, Sequence
from itertools import product

type Lines = frozenset[int]
"""Places in the talk: 0 is the first line of the meeting."""


def apart(one: Lines, other: Lines) -> int:
    """How many lines lie between them. 0 if they share a line."""
    return min((abs(a - b) for a, b in product(one, other)), default=10**9)


def closeness(one: Lines, other: Lines) -> tuple[int, float]:
    """The more lines they share the closer they are, and then the fewer lines only one of them has."""
    shared = len(one & other)
    return shared, shared / len(one | other) if one or other else 0.0


def pairs(
    left: Sequence[Lines],
    right: Sequence[Lines],
    fits: Callable[[int, int], bool] = lambda _left, _right: True,
    near: int = 0,
) -> dict[int, int]:
    """Which of the left belongs to which of the right. Each has at most one partner, and the closest come first.

    `near` is how many lines they may be apart. `fits` says whether two may be partners at all.
    """
    possible = [
        (-shared, -part, between, a, b)
        for (a, one), (b, other) in product(enumerate(left), enumerate(right))
        if (between := apart(one, other)) <= near and fits(a, b)
        for shared, part in [closeness(one, other)]
    ]
    found: dict[int, int] = {}
    for *_, a, b in sorted(possible):
        if a not in found and b not in found.values():
            found[a] = b
    return found
