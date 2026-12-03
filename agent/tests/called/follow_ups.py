"""Asks Claude who is meant by words that come after an answer without the agent's name.

    uv run python -m tests.called.follow_ups                with the saved replies, for free
    uv run python -m tests.called.follow_ups --real         with real calls, which are paid for
    uv run python -m tests.called.follow_ups --real --save  the same, and the replies are saved for the next time

The words are in `follow_ups.toml`. The records are those of the test dialogue, and the board has two open ideas.
"""

import asyncio
import sys
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from buildberry.answer import Asked, write_answer
from buildberry.called.calls import called_settings
from buildberry.called.dialogue import decisions, record_of
from buildberry.called.orders import read_order
from buildberry.claude import Claude, Trace
from buildberry.claude.offline import Replies
from buildberry.claude.options import ClaudeSettings
from buildberry.contracts.decision import DecisionRecord
from buildberry.contracts.events import Answer, Line, Meeting, Speaker
from buildberry.contracts.steps import AddCard, Author, Step
from buildberry.hub.state import State
from buildberry.notes.dialogue import BEGAN_AT
from buildberry.settings import load

HERE = Path(__file__).parent


@dataclass(frozen=True)
class FollowUp:
    asked: str
    answer: str
    words: str
    for_it: str


def follow_ups() -> Iterator[FollowUp]:
    for talk in tomllib.loads((HERE / "follow_ups.toml").read_text(encoding="utf-8"))["talk"]:
        for then in talk["then"]:
            yield FollowUp(talk["asked"], talk["answer"], then["words"], then["for_it"])


def replies() -> Replies:
    return Replies(HERE / "replies")


async def judge(claude: Claude, one: FollowUp) -> str:
    """How the agent takes these words, in the terms of `follow_ups.toml`."""
    records = {record.shared.id: record for record in (record_of(card, "corrected") for card in decisions("corrected"))}
    state, line = _meeting(one)
    asked, before = Asked(line.text, "follow_up", (line,)), called_settings().lines_before
    answered = await write_answer(claude, state, records, asked, before, lambda _: None)
    if answered.kind != "order":
        return "nobody" if answered.kind == "not_for_me" else "answer"

    def look() -> tuple[State, dict[str, DecisionRecord]]:
        return state, records

    plan = (await read_order(claude, look, asked, before)).plan
    if plan is None or not plan.actions:
        return "an order that does nothing"
    return "replace" if plan.replaces else plan.meant_for


def _meeting(one: FollowUp) -> tuple[State, Line]:
    """The meeting right after the answer, and the line that follows."""
    meeting = Meeting(
        id="meeting-login",
        title="Login",
        mode="table",
        people=("Asha", "Kabir"),
        words=(),
        began_at=BEGAN_AT,
        length=None,
    )
    state = State(meeting=meeting, clock=30_000)
    ideas = (("card-next", "Keep Next.js for the frontend"), ("card-vite", "Move the frontend to Vite"))
    for number, (card, text) in enumerate(ideas, start=1):
        action = AddCard(card=card, kind="idea", text=text)
        state.steps.append(Step(number=number, at=number * 1000, author=Author(kind="agent"), lines=(), action=action))
    for step in state.steps:
        state.replay.apply(step)
    state.speakers["speaker-1"] = Speaker(id="speaker-1", name="Asha")
    said = Line(id="line-1", speaker="speaker-1", text=one.asked, start=15_000, end=18_000, settled=True)
    then = Line(id="line-2", speaker="speaker-1", text=one.words, start=26_000, end=30_000, settled=True)
    state.lines = {line.id: line for line in (said, then)}
    state.answers["answer-1"] = Answer(
        id="answer-1",
        question=one.asked,
        hand=None,
        text=one.answer,
        records=(),
        clip=None,
        voice="finished",
        said=one.answer,
    )
    return state, then


async def main(real: bool, save: bool) -> None:
    traces: list[Trace] = []
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": not real})
    async with Claude(settings, replies=replies(), save=save, on_trace=traces.append) as claude:
        for one in follow_ups():
            found = await judge(claude, one)
            print(f"{'  ' if found == one.for_it else 'x '}{found:8} {one.words}")
    print(f"{len(traces)} calls, ${sum(trace.usd for trace in traces):.3f}")


if __name__ == "__main__":
    asyncio.run(main("--real" in sys.argv, "--save" in sys.argv))
