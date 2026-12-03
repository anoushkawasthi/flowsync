"""Follows the board, and compares each decision that a person makes final with the older ones.

The card is final at once. The question comes when they've been compared, and only about a clear clash. It doesn't wait
for the new decision's record, because the card's own words are what the person settled.
"""

import asyncio
import logging
from uuid import uuid4

from ..bus import Bus
from ..claude import Claude, ClaudeError
from ..contracts.base import Pattern
from ..contracts.decision import SharedDecision
from ..contracts.events import (
    ConflictQuestion,
    ConflictQuestionAnswered,
    ConflictQuestionAsked,
    OlderDecision,
    StepMade,
)
from ..contracts.inside import ComparingDecisions, MeetingEnded, MeetingStarted, RecordSaved
from ..contracts.steps import Card, Step
from ..hub.state import State
from ..hub.store import Store
from ..settings import SettingsError
from .compare import compare

log = logging.getLogger(__name__)

TAKEN: tuple[type[Pattern], ...] = (
    MeetingStarted,
    MeetingEnded,
    StepMade,
    RecordSaved,
    ConflictQuestionAsked,
    ConflictQuestionAnswered,
)
"""What it has to be handed, in the order it was published."""

TOGETHER = 0.05
"""Seconds before a decision is compared. A question that an undo opens again arrives in that time."""

WAIT_FOR_RECORDS = 30.0
"""The most seconds to wait for the records of what was settled just before."""


class Conflicts:
    """The decisions of the meeting that's on, or of the last one: people may settle something after it ended."""

    def __init__(self, bus: Bus, claude: Claude, store: Store) -> None:
        self._bus = bus
        self._claude = claude
        self._store = store
        self._records = {name: record.shared for name, record in store.records().items()}
        self._tasks: set[asyncio.Task[None]] = set()
        self._news = asyncio.Event()
        """Set whenever something arrived."""
        self._open(store.latest())

    def take(self, message: Pattern) -> None:
        state = self._state
        match message:
            case MeetingStarted():
                if state.meeting is None or state.meeting.id != message.meeting.id:
                    self.close()
                    self._open(self._store.load(message.meeting.id) or State(meeting=message.meeting))
            case MeetingEnded():
                if state.meeting and state.meeting.id == message.meeting.id:
                    state.meeting = message.meeting
            case StepMade():
                if message.step.number == state.replay.next_number:  # an earlier one came with what was saved
                    for card in self._play(message.step):
                        if message.step.author.kind == "person" and not self._is_from_before(card):
                            self._start(card.id, message.step.number)
            case RecordSaved():
                self._records[message.record.shared.id] = message.record.shared
            case ConflictQuestionAsked():
                state.conflict_questions[message.question.id] = message.question
            case ConflictQuestionAnswered():
                state.conflict_questions.pop(message.question, None)
        self._news.set()

    @property
    def busy(self) -> bool:
        """Whether something is being compared."""
        return bool(self._tasks)

    def close(self) -> None:
        """Drop what's on its way."""
        for task in self._tasks:
            task.cancel()

    def _open(self, saved: State) -> None:
        self._state = saved.copy()
        self._state.replay = State().replay
        self._settled: dict[str, int] = {}
        """The step that last made each card a final decision."""
        for step in saved.steps:
            self._play(step)

    def _play(self, step: Step) -> list[Card]:
        """Play a step. What comes back are the cards that are a final decision now and weren't before."""
        replay = self._state.replay
        before = {card.id for card in replay.board.cards if _is_final(card)}
        new = [card for card in replay.apply(step).cards if _is_final(card) and card.id not in before]
        self._settled |= {card.id: step.number for card in new}
        return new

    def _is_from_before(self, card: Card) -> bool:
        """Whether it only brings a decision of an earlier meeting onto the board."""
        record, meeting = self._records.get(card.record or ""), self._state.meeting
        return record is not None and record.status == "final" and (meeting is None or record.meeting_id != meeting.id)

    # From a final card to a question

    def _start(self, card: str, settled: int) -> None:
        if not self._tasks:
            self._bus.publish(ComparingDecisions(on=True))
        task = asyncio.create_task(self._compare(self._state, card, settled))
        self._tasks.add(task)
        task.add_done_callback(self._finished)

    def _finished(self, task: asyncio.Task[None]) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and (error := task.exception()):
            log.error("comparing a new decision went wrong", exc_info=error)
        if not self._tasks:
            self._bus.publish(ComparingDecisions(on=False))

    async def _compare(self, state: State, name: str, settled: int) -> None:
        await asyncio.sleep(TOGETHER)
        await self._wait_for_records(state, settled)
        against: tuple[OlderDecision, ...] = ()
        compared = None
        while (card := self._still_final(state, name, settled)) and card.text != compared:
            compared = card.text
            older = self._older(card, settled)
            if not older:
                return
            question = next((one.text for one in state.replay.board.cards if one.id == card.parent), None)
            try:
                against = await compare(self._claude, card.text, question, older)
            except (ClaudeError, SettingsError) as error:
                log.warning("%s wasn't compared with the older decisions: %s", name, error)
                return
        log.info("%s was compared, and goes against %s", name, [one.record for one in against])
        if card and against:  # the hub leaves out what isn't final any more
            question_id = f"question-{uuid4().hex[:12]}"
            asked = ConflictQuestion(id=question_id, card=name, against=against)
            self._bus.publish(ConflictQuestionAsked(at=state.now, question=asked))

    def _still_final(self, state: State, name: str, settled: int) -> Card | None:
        """The card, unless somebody took it back, or the board asks about it already."""
        if state is not self._state or self._settled[name] != settled:
            return None
        card = self._cards[name]
        asked = any(
            name == one.card or card.record in {older.record for older in one.against}
            for one in state.conflict_questions.values()
        )
        return card if _is_final(card) and not asked else None

    @property
    def _cards(self) -> dict[str, Card]:
        return {card.id: card for card in self._state.replay.board.cards}

    async def _wait_for_records(self, state: State, settled: int) -> None:
        """Wait until what was settled before this step has its record. Otherwise there's nothing to compare with."""

        def written() -> bool:
            for card in self._cards.values():
                if _is_final(card) and self._settled[card.id] < settled:
                    record = self._records.get(card.record or "")
                    if record is None or record.status != "final":
                        return False
            return True

        try:
            async with asyncio.timeout(WAIT_FOR_RECORDS):
                while state is self._state and not written():
                    self._news.clear()
                    await self._news.wait()
        except TimeoutError:
            log.warning("a decision that was settled before this one has no record yet")

    def _older(self, card: Card, settled: int) -> list[SharedDecision]:
        """The final decisions that were there before this one, without those the team kept next to it."""
        cards, meeting = self._cards, self._state.meeting
        before = {
            one.record for one in cards.values() if one.record and _is_final(one) and self._settled[one.id] < settled
        }
        return [
            record
            for record in self._records.values()
            if record.status == "final"
            and record.id != card.record
            and card.record not in record.conflicts_with
            and (record.id in before or meeting is None or record.meeting_id != meeting.id)
        ]


def _is_final(card: Card) -> bool:
    return card.kind == "decision" and card.status == "final" and card.withdrawn is None
