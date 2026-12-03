"""Saved runs: what one `buildberry score` counted, to compare with another one later.

Each is a file `scores/runs/<number>.json` in the private data. It holds the pairs too, and so what people said.
"""

from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import Field

from ..contracts.base import Pattern
from ..places import data_folder
from .count import Numbers, Pair
from .halves import Half

type Way = Literal["held", "again"]

WAYS: dict[Way, str] = {
    "held": "what really happened in the meeting",
    "again": "a replay of the talk through the program as it is now",
}


class ScoredMeeting(Pattern):
    meeting: str
    title: str
    half: Half
    numbers: Numbers
    pairs: tuple[Pair, ...]


class Run(Pattern):
    number: int
    at: datetime
    way: Way
    usd: float = Field(description="What it cost to make this run. Nothing, for what really happened.")
    prompts: tuple[str, ...] = Field(default=(), description="The prompts and models that a replay used.")
    meetings: tuple[ScoredMeeting, ...]

    def numbers(self, half: Half | None = None, only: frozenset[str] | None = None) -> Numbers:
        """Those of one half, or of both, and only of these meetings."""
        some = (
            one.numbers
            for one in self.meetings
            if (half is None or one.half == half) and (only is None or one.meeting in only)
        )
        return sum(some, Numbers())


class NoRun(Exception):
    """A run that can't be found. The message says which there are."""


def _file(number: int) -> Path:
    return data_folder("scores", "runs") / f"{number}.json"


def numbers_of_runs() -> list[int]:
    return sorted(int(path.stem) for path in data_folder("scores", "runs").glob("*.json") if path.stem.isdigit())


def next_number() -> int:
    return max(numbers_of_runs(), default=0) + 1


def save(run: Run) -> None:
    _file(run.number).write_text(run.model_dump_json(indent=2) + "\n", encoding="utf-8")


def read(number: int) -> Run:
    if not _file(number).exists():
        there = ", ".join(map(str, numbers_of_runs())) or "none"
        raise NoRun(f"There's no run {number}. There are: {there}.")
    return Run.model_validate_json(_file(number).read_bytes())
