"""Made-up pairs of a new decision and an older one, and the count of what's asked about them.

Each pair is compared twice: with the records of a project that has many, and with the older one alone, in the few words
that a person writes on a card.
"""

import asyncio
import tomllib
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict

from ...claude import Claude
from ...contracts.decision import Covers, SharedDecision
from ...judge.cases import decisions
from ..compare import compare

AT_ONCE = 4

type Kind = Literal["clash", "adds", "same", "unrelated"]
type Records = Literal["all of them in full", "one in a few words"]


class Pair(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Kind
    older: str
    new: str
    question: str | None = None


class Result(BaseModel):
    pair: Pair
    records: Records
    against: tuple[str, ...]
    """What the board would ask about."""

    @property
    def right(self) -> bool:
        """It asks about a clash and nothing else, and names the right decision and no other."""
        return self.against == ((self.pair.older,) if self.pair.kind == "clash" else ())


def load_pairs() -> list[Pair]:
    text = (Path(__file__).parent / "pairs.toml").read_text(encoding="utf-8")
    return [Pair.model_validate(pair) for pair in tomllib.loads(text)["pair"]]


async def run(claude: Claude, pairs: Sequence[Pair]) -> list[Result]:
    final = {decision.id: decision for decision in decisions() if decision.status == "final"}
    few = asyncio.Semaphore(AT_ONCE)

    async def one(pair: Pair, records: Records) -> Result:
        older = list(final.values()) if records == "all of them in full" else [_in_a_few_words(final[pair.older])]
        async with few:
            found = await compare(claude, pair.new, pair.question, older)
        return Result(pair=pair, records=records, against=tuple(one.record for one in found))

    return list(
        await asyncio.gather(*(one(pair, records) for records in get_args(Records.__value__) for pair in pairs))
    )


def _in_a_few_words(decision: SharedDecision) -> SharedDecision:
    """As it's recorded when somebody writes it on a card and nobody talks about it."""
    empty = {"choice": decision.title, "why": "", "rejected": (), "conditions": (), "covers": Covers()}
    return decision.model_copy(update=empty)


def table(results: Sequence[Result]) -> str:
    """The counts, and every mistake."""
    lines = ["| Older records | Pair | Compared | Asked | Right | Wrong |", "|---|---|---|---|---|---|"]
    for records in get_args(Records.__value__):
        for kind in get_args(Kind.__value__):
            these = [result for result in results if (result.records, result.pair.kind) == (records, kind)]
            right = sum(result.right for result in these)
            asked = sum(bool(result.against) for result in these)
            lines.append(f"| {records} | {kind} | {len(these)} | {asked} | {right} | {len(these) - right} |")
    wrong = [result for result in results if not result.right]
    lines += ["", f"{len(results) - len(wrong)} right, {len(wrong)} wrong"]
    for result in wrong:
        asked_about = ", ".join(result.against) or "nothing"
        pair = result.pair
        lines.append(f'- {pair.kind} "{pair.new}" with {pair.older}, {result.records}: asked about {asked_about}')
    return "\n".join(lines)
