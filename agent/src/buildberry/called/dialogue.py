"""Plays the test dialogue to the agent, with the hub's real board and the right decision records.

The lines arrive at the moments they were said. Each decision becomes a final record when its last line has been heard,
as if the notes had written it and a person had settled it. So what's tried here is the agent alone.
"""

import asyncio
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from ..bus import Bus
from ..claude import Claude
from ..contracts.base import Pattern
from ..contracts.decision import Condition, DecisionMoment, DecisionRecord, PrivateDecision, RejectedOption
from ..contracts.decision import SharedDecision as Shared
from ..contracts.events import Answer, Heard, Meeting
from ..contracts.inside import AnswerPiece, RecordWritten, SoundReached, StepsProposed
from ..contracts.steps import AddCard, Author, Board, ChangeCard, Step
from ..hearing.dialogue import ExpectedCard, Version, dialogue, lines_of
from ..hearing.script import SETTLES_AFTER
from ..hub.engine import Engine, HubSettings
from ..hub.state import State
from ..hub.store import Store
from ..notes.dialogue import BEGAN_AT, SILENCE
from ..settings import load
from .agent import TAKEN, Agent
from .calls import called_settings

MEETING = "meeting-2026-12-02-login-and-database"


@dataclass
class Played:
    """What came out of one play."""

    answers: list[tuple[int, Answer]] = field(default_factory=list)
    """Each answer, and when in the meeting it was asked for."""
    pieces: dict[str, list[str]] = field(default_factory=dict)
    board: Board = field(default_factory=lambda: Board(last_step=0))
    steps: list[Step] = field(default_factory=list)


async def play(claude: Claude, version: Version) -> Played:
    known = dialogue(version)
    meeting = Meeting(
        id=MEETING,
        title=known.title,
        mode="recording",
        people=known.people,
        words=known.words,
        began_at=BEGAN_AT,
        length=None,
    )
    with TemporaryDirectory(prefix="buildberry-called-") as folder:
        store = Store(Path(folder))
        with store.in_one_piece():
            store.save(State(), State(meeting=meeting))
        try:
            return await _play(claude, version, store)
        finally:
            store.close()


async def _play(claude: Claude, version: Version, store: Store) -> Played:
    bus, played = Bus(), Played()
    engine = Engine(bus, store, load("hub", HubSettings))
    agent = Agent(bus, claude, store, called_settings())
    now = 0

    async def listen() -> None:
        async for message in to_agent:
            agent.take(message)

    pieces = bus.subscribe(AnswerPiece)
    to_agent = bus.subscribe(*TAKEN)
    running = [asyncio.create_task(one) for one in (engine.run(), listen(), agent.run())]
    try:
        for at, messages in _arrives(version):
            now = at
            for message in messages:
                bus.publish(message)
            await rest(lambda: agent.busy, agent.settle)
            new = engine.snapshot().answers[len(played.answers) :]
            played.answers += [(now, answer) for answer in new]
    finally:
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)
    bus.close()
    async for piece in pieces:
        played.pieces.setdefault(piece.answer, []).append(piece.text)
    played.board = engine.snapshot().board
    played.steps = store.latest().steps
    return played


async def rest(busy: Callable[[], bool], settle: Callable[[], Awaitable[None]]) -> None:
    """Wait until everybody has taken what was published and nothing is on its way."""
    while True:
        for _ in range(100):
            await asyncio.sleep(0)
        if not busy():
            return
        await settle()


def _arrives(version: Version) -> Iterator[tuple[int, list[Pattern]]]:
    lines = {line.end + SETTLES_AFTER: line for line in lines_of(version)}
    decided = {max(card.lines, key=lambda name: int(name.removeprefix("line-"))): card for card in decisions(version)}
    for at in sorted({*lines, *range(1000, max(lines) + SILENCE, 1000)}):
        if line := lines.get(at):
            yield at, [Heard(at=at, line=line)]
            if card := decided.get(line.id):
                yield at, _settled(card, version)
        else:
            yield at, [SoundReached(at=at)]


def decisions(version: Version) -> list[ExpectedCard]:
    return [card for card in dialogue(version).answers.cards if card.kind == "decision"]


def _settled(expected: ExpectedCard, version: Version) -> list[Pattern]:
    record = record_of(expected, version)
    card = AddCard(card=f"card-{expected.name}", kind="decision", text=expected.text, record=record.shared.id)
    return [RecordWritten(record=record), StepsProposed(author=Author(kind="person"), lines=(), actions=(card,))]


def record_of(expected: ExpectedCard, version: Version) -> DecisionRecord:
    """The record that should come of these lines."""
    lines = [line for line in lines_of(version) if line.id in expected.lines]
    last = lines[-1]
    return DecisionRecord(
        shared=Shared(
            id=f"decision-{expected.name}",
            title=expected.text,
            choice=f"{expected.text}.",
            why=" ".join(f"{reason}." for reason in expected.because),
            rejected=tuple(RejectedOption(option=option, why="") for option in expected.rejected),
            status="final",
            conditions=tuple(Condition(text=condition) for condition in expected.only_while),
            decided_at=BEGAN_AT + timedelta(milliseconds=last.end),
            meeting_id=MEETING,
        ),
        private=PrivateDecision(
            moment=DecisionMoment(
                words=last.text, speaker=None, start=last.start, end=last.end, clip=None, no_clip="no_sound"
            )
        ),
    )


def report(played: Played) -> str:
    lines = [
        f"{at / 1000:6.1f} s  {answer.question}\n{'':10}{answer.text}  [{', '.join(answer.records) or 'no record'}]"
        for at, answer in played.answers
    ]
    for step in played.steps:
        if step.lines or isinstance(step.action, ChangeCard):
            lines.append(f"step {step.number} by {step.author.kind}, from {', '.join(step.lines)}: {step.action}")
    return "\n".join(lines)
