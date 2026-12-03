"""Plays a labelled made-up meeting and scores it, with every card that doesn't belong on the board.

    uv run python -m tests.small_talk.play                with the saved replies, for free
    uv run python -m tests.small_talk.play --real         with real calls, which are paid for
    uv run python -m tests.small_talk.play --real --save  the same, and the replies are saved for the next time
    uv run python -m tests.small_talk.play whole          the meeting of `tests/whole`, with its replies

`meeting.toml` is mostly small talk: what people say to each other, about the agent and to it, besides the project. The
numbers are those of `buildberry score --replay`.
"""

import asyncio
import os
import sys
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from buildberry.brand import brand
from buildberry.claude import Claude
from buildberry.claude.offline import Replies
from buildberry.claude.options import ClaudeSettings
from buildberry.contracts.decision import DecisionRecord, PrivateDecision, SharedDecision
from buildberry.contracts.events import Line, Meeting
from buildberry.scores import again
from buildberry.scores.count import Counted, count
from buildberry.scores.folder import ScoresSettings
from buildberry.scores.held import AgentsCard, Held
from buildberry.scores.sheet import Called, Form, Thing, empty_form
from buildberry.settings import load

from ..scores import labels
from ..whole import play as whole
from ..whole.meeting import earlier_records, the_meeting

HERE = Path(__file__).parent
WORD_MS = 300
BETWEEN_MS = 700
ANSWER_MS = 5000
"""How long everybody waits after a line that's for the agent."""


@dataclass(frozen=True)
class Labelled:
    held: Held
    """Only what was said. What the agent makes of it comes from playing it."""
    form: Form
    before: list[DecisionRecord]
    replies: Replies


def small_talk() -> Labelled:
    text = (HERE / "meeting.toml").read_text(encoding="utf-8").replace("{agent}", brand().agent.name)
    found: dict[str, Any] = tomllib.loads(text)
    voices = {name: f"speaker-{number}" for number, name in enumerate(found["people"], start=1)}
    lines, at = [], 1000
    for number, (who, said) in enumerate(found["lines"], start=1):
        end = at + WORD_MS * len(said.split())
        lines.append(Line(id=f"line-{number}", speaker=voices[who], text=said, start=at, end=end, settled=True))
        at = end + (ANSWER_MS if number in found["answered"] else BETWEEN_MS)
    meeting = Meeting(
        id="meeting-small-talk",
        title=found["title"],
        mode="table",
        people=tuple(found["people"]),
        words=tuple(found["words"]),
        began_at=found["began_at"],
        length=at,
    )
    held = Held(meeting, lines, {voice: name for name, voice in voices.items()}, cards=[])
    form = empty_form(held)
    form.things = [Thing(*label) for label in found["labels"]]
    form.calls = [Called(line, line in found["answered"]) for line in (*found["answered"], *found["not_for_it"])]
    before = [
        DecisionRecord(
            shared=SharedDecision(
                **record,
                rejected=(),
                status="final",
                decided_at=meeting.began_at - timedelta(days=14),
                meeting_id="meeting-earlier",
            ),
            private=PrivateDecision(moment=None),
        )
        for record in found["records"]
    ]
    return Labelled(held, form, before, Replies(HERE / "replies"))


def saath_chalo() -> Labelled:
    """The meeting of `tests/whole`."""
    made_up = the_meeting()
    voices, lines = whole.heard()
    meeting = Meeting(
        id="meeting-2026-12-03-saath-chalo",
        title=made_up.title,
        mode="table",
        people=made_up.people,
        words=made_up.words,
        began_at=whole.BEGAN_AT,
        length=max(line.end for line in lines),
    )
    held = Held(meeting, lines, voices, cards=[])
    before = earlier_records(made_up, whole.BEGAN_AT)
    return Labelled(held, labels.fill_in(empty_form(held)), before, whole.replies())


async def play(claude: Claude, bill: again.Bill, one: Labelled) -> tuple[Held, Counted]:
    """What the agent makes of it. The data folder has to be one that's new, and `bill` gets the traces."""
    settings = load("scores", ScoresSettings)
    held = await again.play(claude, bill, one.held, one.form, one.before, settings)
    return held, count(held, one.form, settings)


def extra_cards(held: Held, form: Form) -> list[AgentsCard]:
    """The cards that come from talk in which nothing for the board was said."""
    number = {row.id: row.number for row in form.rows}
    worth = {line for thing in form.things for line in thing.lines}
    return [card for card in held.cards if not worth & {number[name] for name in card.lines if name in number}]


def show(held: Held, counted: Counted, form: Form) -> Iterator[str]:
    for card in held.cards:
        yield f"{'option' if card.option else card.kind:7} {card.text}  {' '.join(card.lines)}"
    for answer in held.answers:
        yield f"{answer.question} -> {answer.text} {' '.join(answer.records)}"
    numbers = counted.numbers
    yield f"decisions {numbers.finals_found} of {numbers.finals}, {numbers.finals_nobody_made} that nobody made"
    yield f"jobs {numbers.jobs_found} of {numbers.jobs}, {numbers.jobs_nobody_has} that nobody has"
    yield f"ideas {numbers.ideas_found} of {numbers.ideas}, open questions {numbers.opens_found} of {numbers.opens}"
    yield f"calls {numbers.calls_answered} of {numbers.calls}, {numbers.uncalled} answers to nobody"
    yield f"extra cards {len(extra_cards(held, form))} of {len(held.cards)}"


async def main(one: Labelled, real: bool, save: bool) -> None:
    settings = load("claude", ClaudeSettings).model_copy(update={"offline": not real})
    bill = again.Bill(most_usd=0.6, tries=settings.tries)
    with TemporaryDirectory(prefix="buildberry-small-talk-") as folder:
        (Path(folder) / "money").symlink_to(Path.home() / "buildberry-data" / "money")
        os.environ["BUILDBERRY_DATA"] = folder
        async with Claude(settings, replies=one.replies, save=save, on_trace=bill.add) as claude:
            held, counted = await play(claude, bill, one)
    print("\n".join(show(held, counted, one.form)))
    print(f"{', '.join(sorted(bill.prompts))}\n${bill.usd:.3f}")


if __name__ == "__main__":
    asyncio.run(
        main(saath_chalo() if "whole" in sys.argv else small_talk(), "--real" in sys.argv, "--save" in sys.argv)
    )
