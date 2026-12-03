"""Follows a meeting and decides when something is done.

It keeps its own copy of the meeting from what the hub publishes, so it knows the board that Claude is asked about.
Lines are read as soon as they're settled. Only one reading is on its way at a time, and the lines that come meanwhile
are read together right after it.

What a reading finds isn't always shown at once. A "final, or just an idea?" question is, with the card it's about. The
other cards are held back until a few seconds have gone by since the last ones, so the board doesn't change all the
time. The seconds are counted in the meeting's sound. The next reading knows the cards that are held back.

When Claude can't be reached, the lines wait and are read together a few seconds later.
"""

import asyncio
import logging
from collections.abc import Coroutine
from contextlib import suppress
from dataclasses import replace
from typing import Any, Literal

from pydantic import Field

from ..bus import Bus
from ..called.rest import Rest
from ..claude import CallFailed, Claude, ClaudeError, LimitReached, NoSavedReply
from ..claude.errors import CounterBroken
from ..contracts.base import Pattern
from ..contracts.decision import DecisionRecord
from ..contracts.events import (
    Ask,
    FinalQuestion,
    FinalQuestionAnswered,
    FinalQuestionAsked,
    Heard,
    ServiceHealth,
    Speakers,
    StepMade,
)
from ..contracts.inside import MeetingEnded, MeetingStarted, RecordSaved, RecordWritten, SoundReached, StepsProposed
from ..contracts.replay import StepRefused
from ..contracts.steps import AddCard, Board, Card, CardChanges, ChangeCard, LinkCards, Step, StepAction, Withdraw
from ..hub.state import State
from ..hub.store import Store
from ..settings import Settings, SettingsError
from .record import Around, Settled, around, follow_board, plain_record, write_record
from .talk import AGENT, Batch, read_talk
from .words import name_for, settled_lines

log = logging.getLogger(__name__)

TAKEN: tuple[type[Pattern], ...] = (
    MeetingStarted,
    MeetingEnded,
    SoundReached,
    Heard,
    Ask,
    Speakers,
    StepMade,
    FinalQuestionAsked,
    FinalQuestionAnswered,
    RecordSaved,
)
"""What it has to be handed, in the order it was published."""

UNREACHABLE = (CallFailed, LimitReached, CounterBroken, NoSavedReply, SettingsError)
"""There's no reply now, and there may be one later."""

TOGETHER = 0.1
"""Seconds before a record is written. The steps of one batch arrive in that time."""

TRIES_AFTER_THE_END = 3


class NotesSettings(Settings):
    batch_seconds: float = Field(ge=0, description="Seconds of the meeting between two batches of cards.")
    lines_before: int = Field(ge=0, description="How many earlier lines go along with the new ones.")
    most_new_lines: int = Field(ge=1, description="The most new lines in one reading.")
    lines_around: int = Field(ge=0, description="How many lines around a decision's own lines its record is made from.")


class Notes:
    """The notes of the meeting that's on, or of the last one: its questions may be answered after it ended."""

    def __init__(self, bus: Bus, claude: Claude, store: Store, settings: NotesSettings) -> None:
        self._bus = bus
        self._claude = claude
        self._store = store
        self._settings = settings
        self._tasks: set[asyncio.Task[None]] = set()
        self._records = store.records()
        self._note: str | None = None
        """What the board was last told about Claude."""
        self._open(store.latest())

    def take(self, message: Pattern) -> None:
        """Note what the hub or another part published, and start what's due."""
        state = self._state
        board_changed = True
        match message:
            case MeetingStarted():
                if state.meeting is None or state.meeting.id != message.meeting.id:
                    self._open(self._store.load(message.meeting.id) or State(meeting=message.meeting))
            case MeetingEnded():
                if state.meeting and state.meeting.id == message.meeting.id:
                    state.meeting = message.meeting
            case SoundReached():
                state.reach(message.at)
                self._rest.reach(message.at)
                board_changed = False
            case Ask():
                if message.text is None:
                    self._rest.press(state.clock)
                board_changed = False
            case Heard():
                if self._rest.hear(message.line):
                    self._read.add(message.line.id)  # it's the agent's own to do
                state.lines[message.line.id] = message.line
                state.reach(max(message.at or 0, message.line.end))
                board_changed = False
            case Speakers():
                state.speakers = {speaker.id: speaker for speaker in message.speakers}
            case StepMade():
                if message.step.number == state.replay.next_number:  # an earlier one came with what was saved
                    self._play(message.step)
            case FinalQuestionAsked():
                state.questions[message.question.id] = message.question
            case FinalQuestionAnswered():
                state.questions.pop(message.question, None)
            case RecordSaved():
                self._records[message.record.shared.id] = message.record
        self._look_at_talk()
        if board_changed:
            self.look_at_board()

    @property
    def busy(self) -> bool:
        """Whether something is on its way."""
        return bool(self._tasks)

    async def settle(self) -> None:
        """Wait until nothing is on its way."""
        while self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    def close(self) -> None:
        """Drop what's on its way."""
        for task in self._tasks:
            task.cancel()

    # The meeting as it is now

    def _open(self, saved: State) -> None:
        self._state = replace(saved.copy(), steps=[], replay=State().replay)
        self._settled: dict[str, Settled] = {}
        self._written: dict[str, Around] = {}
        """What was on the board about a decision when its record was written."""
        self._writing: set[str] = set()
        self._reading = False
        self._bad_replies = 0
        self._again_at = 0.0
        """When in the meeting lines are read again after a reading that failed."""
        self._shown = -self._settings.batch_seconds * 1000
        """When in the meeting the last batch of cards was shown."""
        self._held: list[StepsProposed] = []
        """What was found and isn't shown yet."""
        self._sent: list[StepsProposed | FinalQuestion] = []
        """What was published since the last reading began. The hub may not have made it yet."""
        self._asked_lines: dict[str, tuple[str, ...]] = {}
        """The lines of the last question about each card."""
        self._proposed: set[tuple[str, str]] = set()
        meeting = saved.meeting
        self._decided_before = [
            f"{record.shared.title}: {record.shared.choice}"
            for record in self._records.values()
            if record.shared.status == "final" and (meeting is None or record.shared.meeting_id != meeting.id)
        ]
        for step in saved.steps:
            self._play(step)
        for card in self._state.replay.board.cards:
            if card.record is not None:
                self._written[card.id] = around(card, self._state)[0]
        self._rest = Rest()
        for_agent = {line.id for line in settled_lines(saved) if self._rest.hear(line)}
        self._read = self._read_before(saved) | for_agent

    def _read_before(self, saved: State) -> set[str]:
        """The lines that were read before the program was stopped: up to the last one that's on the board."""
        lines = settled_lines(saved)
        if not saved.on:
            return {line.id for line in lines}
        on_board = {line for step in saved.steps for line in step.lines}
        on_board |= {line for question in saved.questions.values() for line in question.lines}
        last = max((place for place, line in enumerate(lines) if line.id in on_board), default=-1)
        return {line.id for line in lines[: last + 1]}

    def _play(self, step: Step) -> None:
        state = self._state
        before = {card.id: card for card in state.replay.board.cards}
        for question in state.questions.values():
            self._asked_lines[question.card] = question.lines
        for card in state.replay.apply(step).cards:
            was = before.get(card.id)
            if card.kind == "decision" and (was is None or was.kind != "decision"):
                lines = self._asked_lines.get(card.id) or step.lines or card.lines
                self._settled[card.id] = Settled(by=step.author.name, at=step.at, lines=lines)
        state.steps.append(step)
        state.reach(step.at)

    def _look_at_talk(self) -> None:
        """Show what was held back and read the new lines, if it's time."""
        state = self._state
        self._show_cards()
        may_read = not self._reading and (state.clock >= self._again_at or not state.on)
        if state.meeting and may_read and self._new_lines():
            self._reading = True
            self._start(self._read_talk(state))

    def look_at_board(self) -> None:
        """Do what follows from a decision that was made, undone, withdrawn or replaced."""
        state = self._state
        board = state.replay.board
        for card in board.cards:
            self._keep_answer(card, board)
            if record := follow_board(card, state, self._records):
                self._save(record)
            if card.id not in self._writing and self._needs_writing(card):
                self._writing.add(card.id)
                self._start(self._write(card.id, state))

    def _start(self, work: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._finished)

    def _finished(self, task: asyncio.Task[None]) -> None:
        self._tasks.discard(task)
        if task.cancelled():
            return
        if error := task.exception():
            log.error("the notes went wrong", exc_info=error)
        self._look_at_talk()
        self.look_at_board()

    # From talk to cards

    def _new_lines(self) -> list[str]:
        """The lines that the next reading is about."""
        return [line.id for line in settled_lines(self._state) if line.id not in self._read]

    def _with_unmade(self, state: State) -> State:
        """The meeting with what was found already and isn't on the board yet."""
        coming = [*self._sent, *self._held]
        self._sent = []
        state = state.copy()
        records = {name: record.shared for name, record in self._records.items()}
        for one in coming:
            if isinstance(one, FinalQuestion):
                state.questions[one.id] = one
                continue
            replay = state.replay.copy()
            try:
                for action in one.actions:
                    replay.check(action, one.author, records)
                    number = replay.next_number
                    replay.apply(Step(number=number, at=state.clock, author=one.author, lines=one.lines, action=action))
            except StepRefused:
                continue  # it's there by now, or the hub won't make it either
            state.replay = replay
        return state

    async def _read_talk(self, state: State) -> None:
        try:
            for _ in range(TRIES_AFTER_THE_END):
                if await self._read_once(state) or state.on or state is not self._state:
                    return
                # Nothing more will be heard, so nothing else starts another try.
                await asyncio.sleep(self._settings.batch_seconds)
            self._read.update(self._new_lines())
        finally:
            if state is self._state:
                self._reading = False

    async def _read_once(self, state: State) -> bool:
        """Read the new lines, and show what they change. False if they have to be read again."""
        lines = settled_lines(state)
        unread = set(self._new_lines()[: self._settings.most_new_lines])
        new = [self._rest.of(line) for line in lines if line.id in unread]
        earlier = [line for line in lines if line.id in self._read and line.start <= new[0].start]
        before = earlier[max(len(earlier) - self._settings.lines_before, 0) :]
        batch = Batch()
        try:
            records = [record.shared for record in self._records.values()]
            batch = await read_talk(self._claude, self._with_unmade(state), before, new, self._decided_before, records)
        except UNREACHABLE as error:
            self._tell(str(error))
            self._again_at = state.clock + self._settings.batch_seconds * 1000
            return False
        except Exception as error:
            # It may go better once more, with the lines that come next. After that they're left out.
            log.log(logging.WARNING if isinstance(error, ClaudeError) else logging.ERROR, "no cards: %r", error)
            self._bad_replies += 1
            if self._bad_replies < 2:
                self._again_at = state.clock + self._settings.batch_seconds * 1000
                return False
        else:
            self._tell(None)
        if state is not self._state:  # another meeting is on, and its lines may have the same IDs
            return True
        self._bad_replies = 0
        self._read.update(line.id for line in new)
        self._held += batch.steps
        self._show_cards()
        for question in batch.questions:
            self._show(self._belongs_to(question))
            self._sent.append(question)
            self._bus.publish(FinalQuestionAsked(at=state.now, question=question))
        return True

    def _show_cards(self) -> None:
        """Show what was held back, if the last cards have been there for a while."""
        state = self._state
        if self._held and (not state.on or state.clock - self._shown >= self._settings.batch_seconds * 1000):
            self._shown = state.clock
            self._show(self._held)

    def _show(self, steps: list[StepsProposed]) -> None:
        self._held = [step for step in self._held if step not in steps]
        self._sent += steps
        for step in steps:
            self._bus.publish(step)

    def _belongs_to(self, question: FinalQuestion) -> list[StepsProposed]:
        """What's held back of the card that a question is about: the card, what it's under, and its reasons."""
        cards = {question.card}
        for step in reversed(self._held):
            cards |= {
                one.parent for one in step.actions if isinstance(one, AddCard) and one.card in cards and one.parent
            }
        return [
            step
            for step in self._held
            if any(
                (isinstance(one, AddCard | ChangeCard) and one.card in cards)
                or (isinstance(one, LinkCards) and one.target == question.card)
                for one in step.actions
            )
        ]

    def _tell(self, problem: str | None) -> None:
        """Show on the board whether Claude can be reached."""
        note = f"{problem} New cards wait until it works again." if problem else ""
        if note != self._note:
            self._note = note
            state: Literal["ok", "down"] = "down" if note else "ok"
            self._bus.publish(ServiceHealth(name="claude", label="Claude", state=state, note=note))
        with suppress(CounterBroken):  # whatever was paid for is used all the same
            self._bus.publish(self._claude.counter.money())

    # From a settled card to its record

    def _needs_writing(self, card: Card) -> bool:
        if card.kind != "decision" or card.status != "final" or card.withdrawn is not None:
            return False
        record = self._records.get(card.record or "")
        if card.record is not None and (
            record is None or self._state.meeting is None or record.shared.meeting_id != self._state.meeting.id
        ):
            return False  # it was decided in an earlier meeting
        return self._written.get(card.id) != around(card, self._state)[0]

    async def _write(self, name: str, state: State) -> None:
        try:
            await asyncio.sleep(TOGETHER)
            if (card := self._card(name, state)) is None:
                return
            # Noted before it's tried, so what goes wrong isn't paid for again and again.
            self._written[name], _ = around(card, state)
            settled = self._settled[name]
            others = {person for meeting in self._store.meetings() for person in meeting.people}
            record = None
            try:
                record = await write_record(
                    self._claude, state, card, settled, self._records, others, self._settings.lines_around
                )
            except (ClaudeError, SettingsError) as error:
                log.warning("Claude didn't write the record of %s: %s", name, error)
                if isinstance(error, UNREACHABLE):
                    self._tell(str(error))
            else:
                self._tell(None)
            if (card := self._card(name, state)) is None:
                if state is self._state:
                    del self._written[name]
                return
            if record is None and card.record is None:
                record = plain_record(state, card, settled, self._records, others)
            if record is not None:
                self._save(record)
                if card.record is None:
                    self._propose((), ChangeCard(card=name, changes=CardChanges(record=record.shared.id)))
        finally:
            self._writing.discard(name)

    def _card(self, name: str, state: State) -> Card | None:
        """The card, if it's still a decision of the meeting that's shown."""
        if state is not self._state:
            return None
        card = next(card for card in state.replay.board.cards if card.id == name)
        return card if card.kind == "decision" and card.withdrawn is None else None

    def _save(self, record: DecisionRecord) -> None:
        self._records[record.shared.id] = record
        self._bus.publish(RecordWritten(record=record))

    def _keep_answer(self, card: Card, board: Board) -> None:
        """A final option answers its question, until somebody undoes it."""
        answers = next(
            (link for link in board.links if link.kind == "answers" and link.source == card.id and not link.withdrawn),
            None,
        )
        final = card.kind == "decision" and card.withdrawn is None
        if final and answers is None and card.parent is not None:
            question = next(other for other in board.cards if other.id == card.parent)
            if question.kind != "question" or question.withdrawn is not None:
                return
            name = name_for("link", f"{card.id.removeprefix('card-')} answers", {link.id for link in board.links})
            actions: list[StepAction] = [LinkCards(link=name, kind="answers", source=card.id, target=question.id)]
            lines, status = self._settled[card.id].lines[-1:], "done"
        elif not final and answers is not None and answers.author == AGENT:
            question = next(other for other in board.cards if other.id == answers.target)
            name = answers.id
            actions = [Withdraw(target=name, why="No longer final")]
            lines, status = (), "open"
        else:
            return
        if (name, status) not in self._proposed:  # the step may still be on its way
            self._proposed.add((name, status))
            if question.kind == "question" and question.status != status:
                actions.append(ChangeCard(card=question.id, changes=CardChanges(status=status)))
            self._propose(lines, *actions)

    def _propose(self, lines: tuple[str, ...], *actions: StepAction) -> None:
        self._bus.publish(StepsProposed(author=AGENT, lines=lines, actions=actions))
