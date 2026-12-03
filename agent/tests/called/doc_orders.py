"""Asks Claude what people mean when they speak of the planning doc, with the real agent and board and a made-up doc.

    uv run python -m tests.called.doc_orders                with the saved replies, for free
    uv run python -m tests.called.doc_orders --real         three times each, with real calls, which are paid for
    uv run python -m tests.called.doc_orders --real --save  the same, and the last replies are saved for the next time

The orders are in `doc_orders.toml`.
"""

import asyncio
import re
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pydantic import BaseModel

from buildberry.called import orders
from buildberry.claude import Claude, Trace
from buildberry.claude.options import ClaudeSettings
from buildberry.settings import load
from buildberry.tracker.planning import Idea, Planning

from .conftest import Room
from .follow_ups import replies

HERE = Path(__file__).parent
TIMES = 3


class DocOrder(BaseModel):
    talk: list[str]
    words: str
    doc: list[str] = []
    board: list[str] = []
    says: str = ""
    asks: bool = False
    then: str | None = None


@dataclass
class Doc(Planning):
    ideas: list[Idea] = field(default_factory=list)

    async def add(self, idea: Idea) -> str:
        self.ideas.append(idea)
        return "https://docs.google.com/document/d/made-up/edit"


@dataclass
class Came:
    """What came of one order."""

    said: list[str]
    doc: list[str]
    board: list[str]
    asked_first: bool
    """It asked back, and had done nothing until then."""

    def is_right_for(self, one: DocOrder) -> bool:
        return (
            _one_with(one.doc, self.doc)
            and _one_with(one.board, self.board)
            and self.asked_first == one.asks
            and bool(self.said and re.search(one.says, self.said[-1], re.I))
            and all(text.isascii() for text in (*self.said, *self.doc, *self.board))
        )


def doc_orders() -> list[DocOrder]:
    found = tomllib.loads((HERE / "doc_orders.toml").read_text(encoding="utf-8"))["order"]
    return [DocOrder.model_validate(one) for one in found]


def _one_with(words: list[str], texts: list[str]) -> bool:
    """Whether there's exactly one text and it has all of these words, or none if there are no words."""
    if not words:
        return not texts
    return len(texts) == 1 and all(re.search(word, texts[0], re.I) for word in words)


async def try_out(claude: Claude, one: DocOrder) -> Came:
    doc = Doc()
    with TemporaryDirectory(prefix="buildberry-doc-") as folder, patch.object(orders, "planning_of", lambda bus: doc):
        room = Room(Path(folder), claude)
        try:
            await room.begin()
            before = {*room.cards}
            for number, text in enumerate(one.talk):
                await room.hear(text, at=10 + 5 * number, speaker=f"speaker-{number % 2 + 1}")
            await room.hear(one.words, at=30)
            await room.silence(until=35)
            asked = [answer.text for answer in room.answers]
            first = bool(asked) and asked[-1].endswith("?") and not doc.ideas and {*room.cards} == before
            if one.then:
                await room.hear(one.then, at=37)
                await room.silence(until=42)
            return Came(
                said=[answer.text for answer in room.answers],
                doc=[idea.text for idea in doc.ideas],
                board=[card.text for name, card in room.cards.items() if name not in before],
                asked_first=first,
            )
        finally:
            await room.stop()


async def main(real: bool, save: bool) -> None:
    traces: list[Trace] = []
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": not real})
    always = 0
    async with Claude(settings, replies=replies(), save=save, on_trace=traces.append) as claude:
        for one in doc_orders():
            print(one.words)
            right = 0
            for _ in range(TIMES if real else 1):
                came = await try_out(claude, one)
                right += came.is_right_for(one)
                print(f"{'  ' if came.is_right_for(one) else 'x '}{came}")
            always += right == (TIMES if real else 1)
    print(f"{always} of {len(doc_orders())} were right every time")
    print(f"{len(traces)} calls, ${sum(trace.usd for trace in traces):.3f}")


if __name__ == "__main__":
    asyncio.run(main("--real" in sys.argv, "--save" in sys.argv))
