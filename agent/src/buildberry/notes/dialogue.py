"""Plays the test dialogue through the notes, and compares what came out with the right answers.

What's said to the agent isn't for the notes. So the job that somebody orders aloud comes from the right answers too.

The hub and the notes are the real ones. The lines arrive at the moments they were said, and the meeting waits while
Claude thinks, so the same replies always give the same board. A made-up person answers each question by the right
answers: final, only an idea, or not a decision.
"""

import asyncio
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from ..bus import Bus
from ..claude import Claude, find_quote
from ..claude.offline import REPLIES, Replies
from ..contracts.base import Pattern
from ..contracts.decision import DecisionRecord
from ..contracts.events import AnswerFinal, EndMeeting, FinalChoice, FinalQuestion, FinalQuestionAsked, Heard, Meeting
from ..contracts.inside import SoundReached, StepsProposed
from ..contracts.steps import AddCard, Author, Board, Card
from ..hearing.dialogue import Dialogue, ExpectedCard, Version, dialogue, lines_of
from ..hearing.script import SETTLES_AFTER
from ..hub.engine import Engine, HubSettings
from ..hub.state import State
from ..hub.store import Store
from ..settings import load
from .follow import TAKEN, Notes, NotesSettings
from .talk import AGENT
from .words import says

BEGAN_AT = datetime.fromisoformat("2026-12-02T15:00:00+05:30")
"""A Wednesday. Days such as "Friday" depend on it, so it's always the same."""

SILENCE = 10_000
"""Milliseconds after the last line."""


def replies_to(version: Version) -> Replies:
    """The saved replies. Both versions begin with the same lines, so each has replies of its own."""
    return Replies(REPLIES / "dialogue" / version)


@dataclass
class Played:
    """Everything that came out of one play."""

    version: Version
    board: Board = field(default_factory=lambda: Board(last_step=0))
    records: dict[str, DecisionRecord] = field(default_factory=dict)
    questions: list[tuple[FinalQuestion, FinalChoice, str | None]] = field(default_factory=list)
    """Each question, how it was answered, and the name of the expected card it was about."""
    batches: list[int] = field(default_factory=list)
    """When in the meeting each batch was shown, without the cards that came early because of a question."""


async def play(claude: Claude, version: Version) -> Played:
    expected = dialogue(version)
    with TemporaryDirectory(prefix="buildberry-notes-") as folder:
        store = Store(Path(folder))
        with store.in_one_piece():
            store.save(State(), State(meeting=_meeting(expected)))
        try:
            return await _play(claude, version, expected, store)
        finally:
            store.close()


def _meeting(expected: Dialogue) -> Meeting:
    return Meeting(
        id="meeting-2026-12-02-login-and-database",
        title=expected.title,
        mode="recording",
        people=expected.people,
        words=expected.words,
        began_at=BEGAN_AT,
        length=None,
    )


def _arrives(version: Version) -> Iterator[tuple[int, Pattern]]:
    """What's published while the dialogue is played, and when."""
    lines = {line.end + SETTLES_AFTER: line for line in lines_of(version)}
    for at in sorted({*lines, *range(1000, max(lines) + SILENCE, 1000)}):
        yield at, Heard(at=at, line=lines[at]) if at in lines else SoundReached(at=at)


async def _play(claude: Claude, version: Version, expected: Dialogue, store: Store) -> Played:
    bus, played = Bus(), Played(version)
    engine = Engine(bus, store, load("hub", HubSettings))
    notes = Notes(bus, claude, store, load("notes", NotesSettings))
    now = 0

    async def take_notes() -> None:
        async for message in to_notes:
            notes.take(message)

    async def answer() -> None:
        asked_at = -1
        async for message in to_person:
            if isinstance(message, StepsProposed):
                if message.author == AGENT and message.lines and now not in (asked_at, *played.batches[-1:]):
                    played.batches.append(now)
                continue
            assert isinstance(message, FinalQuestionAsked)
            asked_at = now
            if played.batches[-1:] == [now]:
                played.batches.pop()
            question = message.question
            choice, name = _right_answer(question, expected, played)
            played.questions.append((question, choice, name))
            bus.publish(AnswerFinal(request=f"answer-{len(played.questions)}", question=question.id, answer=choice))

    async def nothing_left() -> None:
        while True:
            for _ in range(100):  # everybody takes what was published
                await asyncio.sleep(0)
            if not notes.busy:
                return
            await notes.settle()

    to_notes, to_person = bus.subscribe(*TAKEN), bus.subscribe(FinalQuestionAsked, StepsProposed)
    running = [asyncio.create_task(one) for one in (engine.run(), take_notes(), answer())]
    try:
        for at, message in _arrives(version):
            now = at
            bus.publish(message)
            if isinstance(message, Heard):
                for job in _ordered(message.line.id, expected):
                    bus.publish(StepsProposed(author=Author(kind="person"), lines=(message.line.id,), actions=(job,)))
            await nothing_left()
        bus.publish(EndMeeting(request="end"))
        await nothing_left()
    finally:
        notes.close()
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)
    played.board = engine.snapshot().board
    played.records = engine.records()
    return played


def _ordered(line: str, expected: Dialogue) -> Iterator[AddCard]:
    """The job that this line tells the agent to note."""
    if any(call.line == line and call.kind == "order" for call in expected.answers.calls):
        for card in expected.answers.cards:
            if card.kind == "job" and line in card.lines:
                yield AddCard(card=f"card-{card.name}", kind="job", text=card.text, owner=card.owner)


def _right_answer(question: FinalQuestion, expected: Dialogue, played: Played) -> tuple[FinalChoice, str | None]:
    """Which expected card a question is about, going by the line that settled it."""
    final = {name for _, choice, name in played.questions if choice == "final"}
    for card in expected.answers.cards:
        if question.lines[-1] in card.lines and card.name not in final:
            if card.kind == "decision":
                return "final", card.name
            if card.kind == "idea":
                return "idea", card.name
    return "not_a_decision", None


# How good it is


@dataclass(frozen=True)
class Found:
    """One expected card, and what's wrong with it. Nothing is wrong when `problems` is empty."""

    expected: ExpectedCard
    card: Card | None
    record: DecisionRecord | None
    problems: tuple[str, ...]


def compare(played: Played) -> list[Found]:
    """Look for every expected card. Whether the words are good is for a person to read."""
    return [_find(expected, played) for expected in dialogue(played.version).answers.cards]


def _find(expected: ExpectedCard, played: Played) -> Found:
    cards = {card.id: card for card in played.board.cards if card.withdrawn is None}
    if expected.kind == "decision":
        about = [question.card for question, choice, name in played.questions if name == expected.name]
        card = cards.get(about[0]) if about else None
        record = played.records.get(card.record or "") if card else None
        if card is None or card.kind != "decision":
            return Found(expected, None, None, ("nobody was asked about it",))
        if record is None:
            return Found(expected, card, None, ("it has no record",))
        return Found(expected, card, record, tuple(_problems_of(record, expected, played.version)))
    same = [
        card
        for card in cards.values()
        if card.kind == expected.kind and card.status in (None, "open") and {*card.lines} & {*expected.lines}
    ]
    if not same:
        return Found(expected, None, None, (f"there's no such {expected.kind}",))
    best = max(same, key=lambda card: (card.owner == expected.owner, len({*card.lines} & {*expected.lines})))
    problems = []
    if best.owner != expected.owner:
        problems.append(f"the owner is {best.owner}")
    if expected.due != (best.due and f"{best.due:%A}"):
        problems.append(f"it's due {best.due}")
    return Found(expected, best, None, tuple(problems))


def _problems_of(record: DecisionRecord, expected: ExpectedCard, version: Version) -> Iterator[str]:
    shared = record.shared
    rejected = [one.option for one in shared.rejected]
    for option in expected.rejected:
        if not any(says(option, one) for one in rejected):
            yield f"{option} isn't rejected"
    if len(rejected) > len(expected.rejected):
        yield f"rejected: {', '.join(rejected)}"
    if expected.because and not shared.why:
        yield "there's no reason"
    if len(shared.conditions) != len(expected.only_while):
        yield f"{len(shared.conditions)} conditions in place of {len(expected.only_while)}"
    said = [line.text for line in dialogue(version).lines if line.id in expected.lines]
    moment = record.private.moment
    if moment is None or not any(find_quote(moment.words, text) for text in said):
        yield "its words aren't from the lines it was decided in"


def report(played: Played) -> str:
    """Everything that came out, to read."""
    lines = []
    for found in compare(played):
        mark = "ok" if not found.problems else "WRONG: " + "; ".join(found.problems)
        lines.append(f"{found.expected.kind:9} {found.expected.name:22} {mark}")
        if found.card:
            owner = f" ({found.card.owner}, {found.card.due})" if found.card.owner else ""
            lines.append(f"{'':10}{found.card.text}{owner}")
        if found.record:
            shared, moment = found.record.shared, found.record.private.moment
            lines.append(f"{'':10}{shared.title}. {shared.choice}")
            lines.append(f"{'':10}why: {shared.why}")
            lines += [f"{'':10}not: {one.option}: {one.why}" for one in shared.rejected]
            lines += [f"{'':10}only: {one.text} {one.check}" for one in shared.conditions]
            lines.append(f"{'':10}areas: {', '.join(shared.covers.areas)}; said: {moment and moment.words}")
    wrong = [question for question, _, name in played.questions if name is None]
    lines += [f"WRONG: it asked about {question.text} {question.lines}" for question in wrong]
    matched = {found.card.id for found in compare(played) if found.card}
    lines.append("The other cards:")
    for card in played.board.cards:
        if card.id not in matched:
            link = " ".join(f"{link.kind} {link.target}" for link in played.board.links if link.source == card.id)
            gone = f"  [withdrawn: {card.withdrawn}]" if card.withdrawn else ""
            lines.append(f"  {card.kind:8} {card.text} {card.status or ''} {link} {', '.join(card.lines)}{gone}")
    gaps = [later - earlier for earlier, later in zip(played.batches, played.batches[1:], strict=False)]
    lines.append(f"{len(played.batches)} batches, the closest two {min(gaps, default=0) / 1000:.1f} s apart")
    return "\n".join(lines)
